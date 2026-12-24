"""qBittorrent Web API client (localhost, no login: bypass_local_auth) + a completion watcher.

qBittorrent removes a torrent the moment it completes (ratio/seed-time limits are 0 with action "remove"),
so the watcher records every torrent it sees in the `items` table and decides, when one disappears,
whether it finished (files at save_path/name) or was removed.
"""
import asyncio, logging, os, time
from pathlib import Path

import httpx

from . import filing, store
from .config import CFG

log = logging.getLogger("uvicorn.error")
API = CFG["qbittorrent"]["api"].rstrip("/")
UP_STATES = {"uploading", "stalledUP", "pausedUP", "queuedUP", "forcedUP", "checkingUP"}
# The only preferences this app will ever write. Seeding policy is deliberately absent (read-only).
SPEED_KEYS = {"dl_limit", "up_limit", "alt_dl_limit", "alt_up_limit"}
SEED_KEYS = ("max_ratio_enabled", "max_ratio", "max_seeding_time_enabled", "max_seeding_time", "max_ratio_act",
             "max_inactive_seeding_time_enabled")
_client = None


class QbitError(Exception):
    pass


def client():
    global _client
    if _client is None:
        _client = httpx.AsyncClient(base_url=API, timeout=10)
    return _client


async def _req(method, path, **kw):
    try:
        r = await client().request(method, path, **kw)
    except httpx.HTTPError as e:
        raise QbitError(f"qBittorrent unreachable at {API}: {e.__class__.__name__}") from e
    if r.status_code == 403:
        raise QbitError("qBittorrent refused the request (403): is 'Bypass authentication for clients on localhost' on?")
    if r.status_code >= 400:
        raise QbitError(f"qBittorrent {path}: HTTP {r.status_code} {r.text[:200]}")
    return r


async def get(path, **params):
    r = await _req("GET", path, params=params or None)
    try:
        return r.json()
    except ValueError:
        return r.text


async def post(path, **data):
    r = await _req("POST", path, data=data)
    return r.text


async def version():
    return await get("/app/version")


async def torrents(**params):
    return await get("/torrents/info", **params)


async def add(magnet, category, h, tags="dash"):
    """Add a magnet that stops as soon as its file list is known; trim_files then picks the files and starts it."""
    _trimmed.discard(h)
    blocked.pop(h, None)
    store.kv_set(f"hold:{h}", True)
    t = await post("/torrents/add", urls=magnet, category=category, autoTMM="true", tags=tags,
                   stopCondition="MetadataReceived")
    if t.strip() != "Ok.":
        raise QbitError(f"qBittorrent did not accept the torrent: {t.strip() or 'empty reply'}")


async def control(action, hashes, **extra):
    h = "|".join(hashes)
    paths = {"pause": "/torrents/pause", "resume": "/torrents/resume", "recheck": "/torrents/recheck",
             "category": "/torrents/setCategory", "delete": "/torrents/delete"}
    if action not in paths:
        raise QbitError(f"unknown action {action}")
    return await post(paths[action], hashes=h, **extra)


async def preferences():
    return await get("/app/preferences")


async def set_preferences(prefs: dict):
    import json
    return await post("/app/setPreferences", json=json.dumps(prefs))


async def settings():
    p = await preferences()
    tr = await get("/transfer/info")
    alt = await get("/transfer/speedLimitsMode")
    ifaces = await get("/app/networkInterfaceList")
    return dict(
        dl_limit=p.get("dl_limit"), up_limit=p.get("up_limit"),
        alt_dl_limit=p.get("alt_dl_limit"), alt_up_limit=p.get("alt_up_limit"),
        alt_mode=str(alt).strip() == "1",
        interface=p.get("current_network_interface") or "", interface_address=p.get("current_interface_address") or "",
        interfaces=[i.get("value") or i.get("name") for i in ifaces] if isinstance(ifaces, list) else [],
        seeding={k: p.get(k) for k in SEED_KEYS},
        paths=dict(save_path=p.get("save_path"), temp_path=p.get("temp_path") if p.get("temp_path_enabled") else None,
                   auto_tmm=p.get("auto_tmm_enabled")),
        autorun=dict(enabled=p.get("autorun_enabled"), program=p.get("autorun_program")),
        transfer=tr,
    )


# ---------------------------------------------------------------- completion watcher
_last = {}          # hash -> last torrent dict seen
_deleted = set()    # hashes this app deleted on purpose
state = dict(ok=None, error=None, ts=0)


def _upsert(t, st):
    c = store.db()
    now = time.time()
    c.execute("""insert into items (hash, name, category, content_path, save_path, tags, source, state, updated_ts)
                 values (?,?,?,?,?,?,?,?,?)
                 on conflict(hash) do update set name=excluded.name, category=excluded.category,
                   content_path=excluded.content_path, save_path=excluded.save_path, tags=excluded.tags,
                   updated_ts=excluded.updated_ts,
                   state=case when items.state in ('downloading','removed') then excluded.state else items.state end""",
              (t["hash"], t["name"], t.get("category") or "", t.get("content_path") or "", t.get("save_path") or "",
               t.get("tags") or "", "poll", st, now))
    c.commit()


def _finish(h, content_path, note):
    c = store.db()
    now = time.time()
    c.execute("""update items set state='finished', content_path=?, finished_ts=coalesce(finished_ts, ?),
                 updated_ts=?, note=? where hash=? and state in ('downloading','removed')""",
              (content_path, now, now, note, h))
    c.commit()


def _final_path(t):
    """Where the content should be once qBittorrent has moved it out of .incomplete."""
    sp, name = t.get("save_path") or "", t.get("name") or ""
    if sp and name and os.path.exists(os.path.join(sp, name)):
        return os.path.join(sp, name)
    cp = t.get("content_path") or ""
    if cp and os.path.exists(cp) and ".incomplete" not in Path(cp).parts:
        return cp
    return None


def _gone(h, t):
    c = store.db()
    if h in _deleted:
        _deleted.discard(h)
        c.execute("update items set state='removed', note='deleted from the dashboard', updated_ts=? where hash=?",
                  (time.time(), h))
        c.commit()
        return
    fp = _final_path(t) if t else None
    if fp and (t is None or t.get("progress", 0) >= 0.999 or t.get("amount_left", 1) == 0 or
               not os.path.exists(os.path.join(CFG["paths"]["incomplete"], t.get("name", "\0")))):
        _finish(h, fp, "completed (removed from qBittorrent by the no-seeding policy)")
    else:
        c.execute("update items set state='removed', note='removed from qBittorrent before completing', "
                  "updated_ts=? where hash=? and state='downloading'", (time.time(), h))
        c.commit()


_trimmed = set()    # hashes whose file priorities were already set this run
blocked = {}        # hash -> why it may not download (nothing in it is a video); kept paused
PAUSED = {"pausedDL", "stoppedDL"}


def _note(h, note):
    store.db().execute("update items set note=? where hash=?", (note, h))
    store.db().commit()


def _in_media(t):
    """Does it save into one of the media folders? Other torrents in qBittorrent are none of our business."""
    sp = Path(os.path.normpath(t.get("save_path") or "/"))
    return any(filing.under(sp, Path(CFG["paths"][k])) for k in ("incoming", "movies", "tv"))


async def trim_files(t):
    """Once a torrent's file list is known, set everything but video and subtitles to 'do not download'.
    Torrents added here wait, paused by qBittorrent itself, until that is done (see add), so nothing else is
    downloaded (bar the edge of a piece shared with a wanted file, in a .parts file that is deleted at the end). One without any video is kept paused. Recorded in the item note."""
    h = t["hash"]
    if h in blocked:
        if t.get("state") not in PAUSED:            # resumed in qBittorrent itself
            await control("pause", [h])
        return
    held = store.kv_get(f"hold:{h}")
    if h in _trimmed or not (held or _in_media(t)):
        return
    files = await get("/torrents/files", hash=h)
    if not files:                       # magnet without metadata yet
        return
    files = {f.get("index", n): f for n, f in enumerate(files)}
    keep, skip = filing.wanted_files([(i, f["name"], f.get("size", 0)) for i, f in files.items()])
    if not keep:
        # not by priority: with every file off, qBittorrent would call the torrent complete
        await control("pause", [h])
        names = [f["name"].rsplit("/", 1)[-1] for f in files.values()]
        blocked[h] = "Blocked: no video files in this torrent (" + ", ".join(names[:4]) + (" …)" if len(names) > 4 else ")")
        store.kv_set(f"hold:{h}", False)
        _note(h, blocked[h])
        return
    skip = [i for i in skip if files[i].get("priority", 1) != 0]
    if skip:
        await post("/torrents/filePrio", hash=h, id="|".join(map(str, skip)), priority=0)
        names = [files[i]["name"].rsplit("/", 1)[-1] for i in skip]
        saved = sum(files[i].get("size", 0) for i in skip)
        _note(h, f"skipped {len(skip)} file(s) that aren't video or subtitles, {saved / 2**20:.1f} MiB: "
                 + ", ".join(names[:6]) + (" …" if len(names) > 6 else ""))
    if held:
        if t.get("state") in PAUSED:
            await control("resume", [h])
        elif not t.get("progress"):
            return                      # qBittorrent is about to pause it; start it on a later poll
        store.kv_set(f"hold:{h}", False)
    _trimmed.add(h)


def remove_parts_file(t):
    """libtorrent keeps the edges of skipped files in '.<hash>.parts' next to the download; drop it once done."""
    for d in {t.get("save_path"), t.get("download_path"), CFG["paths"].get("incomplete")}:
        if d:
            p = Path(d) / f".{t['hash']}.parts"
            if p.is_file():
                try:
                    p.unlink()
                except OSError:
                    pass


async def poll_once():
    lst = await torrents()
    now = {t["hash"]: t for t in lst}
    for h, t in now.items():
        if t.get("progress", 0) < 1:
            try:
                await trim_files(t)
            except Exception as e:          # tried again on the next poll
                log.warning("file filter failed for %s: %r", t.get("name"), e)
        done = t.get("progress", 0) >= 1 or t.get("state") in UP_STATES
        _upsert(t, "downloading")
        if done:
            _finish(h, t.get("content_path") or _final_path(t) or "", "completed")
    for h in list(_last):
        if h not in now:
            _gone(h, _last[h])
            _trimmed.discard(h)             # it may be added again
            blocked.pop(h, None)
            remove_parts_file(_last[h])
    _last.clear()
    _last.update(now)
    return lst


def reconcile_startup():
    """Items left 'downloading' from a previous run that qBittorrent no longer lists."""
    rows = store.db().execute("select * from items where state='downloading'").fetchall()
    return [dict(r) for r in rows]


async def watcher(interval=3):
    first = True
    while True:
        try:
            lst = await poll_once()
            if first:
                listed = {t["hash"] for t in lst}
                for r in reconcile_startup():
                    if r["hash"] not in listed:
                        _gone(r["hash"], dict(name=r["name"], save_path=r["save_path"], content_path=r["content_path"]))
                first = False
            state.update(ok=True, error=None, ts=time.time())
        except QbitError as e:
            state.update(ok=False, error=str(e), ts=time.time())
        except Exception as e:  # never let the watcher die
            state.update(ok=False, error=f"watcher: {e!r}", ts=time.time())
        await asyncio.sleep(interval)


def mark_deleted(hashes):
    _deleted.update(hashes)
