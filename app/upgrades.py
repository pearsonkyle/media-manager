"""Upgrades: everything in the library below a resolution (default 1080p), movies and shows.
Files Plex hasn't analysed are probed with mediainfo in the background (cached by path + size)."""
import json, os, threading, time
from pathlib import Path

from . import library, plex, store
from .config import CACHE
from .naming import O

RANK = {"4K": 5, "1080p": 4, "720p": 3, "576p": 2, "540p": 2, "SD": 1, "": 0}
PROBE_CACHE = CACHE / "probe.json"
_probe = None
_lock = threading.Lock()
probe_state = dict(running=False, done=0, total=0)


def _load():
    global _probe
    if _probe is None:
        try:
            _probe = json.loads(PROBE_CACHE.read_text())
        except Exception:
            _probe = {}
    return _probe


def _key(f):
    return f"{f['file']}|{f.get('size') or 0}"


def known(f):
    """Fill res/codec/bitrate for a file Plex hasn't analysed, from the probe cache."""
    if f.get("res"):
        return f
    hit = _load().get(_key(f))
    if hit and hit.get("res"):
        return dict(f, **hit, probed=True)
    # mediainfo couldn't read it either (e.g. a BDAV stream named .mp4): trust a resolution in the filename
    guess = _name_res(f["file"])
    if guess:
        return dict(f, res=guess, from_name=True)
    return f


def _name_res(path):
    from .torrents import parse
    r = parse(Path(path).name).get("res")
    return {"2160p": "4K", "480p": "SD"}.get(r, r) if r in ("2160p", "1080p", "720p", "576p", "480p") else ""


def _probe_all(files):
    cache = _load()
    probe_state.update(running=True, done=0, total=len(files))
    try:
        for i, f in enumerate(files, 1):
            try:
                dur, w, h, codec, br = O.probe(Path(f["file"]))
                cache[_key(f)] = dict(res=plex.res_label(w, h) if w and h else "", width=w, height=h, codec=codec,
                                      bitrate=br, duration=dur)
            except Exception:
                cache[_key(f)] = dict(res="")
            probe_state["done"] = i
            if i % 50 == 0 or i == len(files):
                with _lock:
                    tmp = PROBE_CACHE.with_suffix(".tmp")
                    tmp.write_text(json.dumps(cache))
                    os.replace(tmp, PROBE_CACHE)
    finally:
        probe_state["running"] = False


def start_probe():
    """Probe (in a thread) library files with unknown resolution that aren't cached yet."""
    if probe_state["running"] or not library.mounted():
        return
    lib = library.get()
    cache = _load()
    todo = [m for m in lib["movies"] if not m.get("res") and _key(m) not in cache and os.path.exists(m["file"])]
    for sh in lib["shows"].values():
        for fs in sh["eps"].values():
            for f in fs[:1]:
                if not f.get("res") and _key(f) not in cache:
                    todo.append(f)
    if todo:
        threading.Thread(target=_probe_all, args=(todo,), daemon=True).start()


def dismissed():
    return set(store.kv_get("upgrade_dismissed", []))


def set_dismissed(ref, on):
    d = dismissed()
    (d.add if on else d.discard)(ref)
    store.kv_set("upgrade_dismissed", sorted(d))


def report(below="1080p"):
    cut = RANK.get(below, 4)
    lib = library.get()
    dis = dismissed()
    movies = []
    for m in lib["movies"]:
        m = known(m)
        r = RANK.get(m.get("res") or "", 0)
        if r >= cut:
            continue
        ref = f"movie:{m['file']}"
        movies.append(dict(title=m["title"], year=m["year"], res=m.get("res") or "", width=m.get("width"),
                           height=m.get("height"), codec=m.get("codec"), bitrate=m.get("bitrate"), size=m.get("size"),
                           file=m["file"], tmdb_id=(m.get("ext") or {}).get("tmdb"), in_plex=m.get("in_plex"),
                           probed=bool(m.get("probed")), from_name=bool(m.get("from_name")), ref=ref, dismissed=ref in dis))
    ids = {v: k for k, v in library.tvmaze_ids().items()}
    shows = []
    for sh in lib["shows"].values():
        seasons = {}
        for (s, e), fs in sh["eps"].items():
            f = known(fs[0])
            res = f.get("res") or ""
            d = seasons.setdefault(s, dict(season=s, total=0, below=0, hist={}, size_below=0))
            d["total"] += 1
            d["hist"][res or "?"] = d["hist"].get(res or "?", 0) + 1
            if RANK.get(res, 0) < cut:
                d["below"] += 1
                d["size_below"] += f.get("size") or 0
        below_n = sum(d["below"] for d in seasons.values())
        if not below_n:
            continue
        hist = {}
        for d in seasons.values():
            for k, v in d["hist"].items():
                hist[k] = hist.get(k, 0) + v
        worst = min((k for k in hist), key=lambda k: RANK.get("" if k == "?" else k, 0))
        ref = f"show:{sh['key']}"
        shows.append(dict(key=sh["key"], title=sh["title"], year=sh["year"], tvmaze_id=ids.get(sh["key"]),
                          total=sum(d["total"] for d in seasons.values()), below=below_n, hist=hist, worst=worst,
                          size_below=sum(d["size_below"] for d in seasons.values()),
                          seasons=sorted((d for d in seasons.values() if d["below"]), key=lambda d: d["season"]),
                          ref=ref, dismissed=ref in dis))
    return dict(below=below, movies=movies, shows=shows, probe=probe_state, built=lib["built"])
