"""Read Plex's library DB from a private copy (db + -wal + -shm). Never opens the live file."""
import os, shutil, sqlite3, tempfile, threading, time
from pathlib import Path
from .config import PLEX_DB_DIR

NAME = "com.plexapp.plugins.library.db"
_lock = threading.Lock()
_tmp = Path(tempfile.mkdtemp(prefix="media-dashboard-plex-"))
_sig = None
_snap = None          # dict built from the copy
_checked = 0


def _signature():
    sig = []
    for suf in ("", "-wal"):
        try:
            st = os.stat(PLEX_DB_DIR / (NAME + suf))
            sig.append((st.st_mtime_ns, st.st_size))
        except FileNotFoundError:
            sig.append(None)
    return tuple(sig)


def res_label(w, h):
    if not w and not h:
        return ""
    w, h = w or 0, h or 0
    if w >= 3200 or h >= 1800:
        return "4K"
    if w >= 1700 or h >= 1000:
        return "1080p"
    if w >= 1100 or h >= 700:
        return "720p"
    if h >= 540 or w >= 900:
        return "576p" if h >= 560 else "540p"
    return "SD"


def _load():
    for suf in ("", "-wal", "-shm"):
        src = PLEX_DB_DIR / (NAME + suf)
        dst = _tmp / (NAME + suf)
        if src.exists():
            shutil.copy2(src, dst)
        elif dst.exists():
            dst.unlink()
    c = sqlite3.connect(f"file:{_tmp / NAME}", uri=True)
    q = lambda sql, *a: c.execute(sql, a).fetchall()
    ext = {}
    for mid, tag in q("""select g.metadata_item_id, t.tag from taggings g join tags t on t.id=g.tag_id
                         where t.tag_type=314"""):
        scheme, _, val = tag.partition("://")
        ext.setdefault(mid, {})[scheme] = val
    shows = {}
    for sid, title, year, guid, phash, thumb in q("""select id,title,year,guid,hash,user_thumb_url from metadata_items
                                                  where metadata_type=2"""):
        shows[sid] = dict(hash=phash, thumb=thumb, id=sid, title=title, year=year, guid=guid, ext=ext.get(sid, {}), episodes=[])
    rows = q("""select ep.id, ep.title, ep."index", se."index", se.parent_id, p.file, m.width, m.height,
                       m.video_codec, m.bitrate, p.size, m.duration, ep.originally_available_at
                from metadata_items ep
                join metadata_items se on se.id = ep.parent_id
                join media_items m on m.metadata_item_id = ep.id and m.deleted_at is null
                join media_parts p on p.media_item_id = m.id
                where ep.metadata_type = 4""")
    for eid, title, idx, sidx, show_id, f, w, h, codec, br, size, dur, _aired in rows:
        if show_id in shows:
            shows[show_id]["episodes"].append(dict(season=sidx, episode=idx, title=title, file=f, width=w,
                                                   height=h, codec=codec, bitrate=br, size=size, duration=dur,
                                                   res=res_label(w, h)))
    movies = []
    for mid, title, year, guid, f, w, h, codec, br, size, dur, phash, thumb in q("""
            select mi.id, mi.title, mi.year, mi.guid, p.file, m.width, m.height, m.video_codec, m.bitrate,
                   p.size, m.duration, mi.hash, mi.user_thumb_url
            from metadata_items mi join media_items m on m.metadata_item_id=mi.id and m.deleted_at is null
            join media_parts p on p.media_item_id=m.id where mi.metadata_type=1"""):
        movies.append(dict(hash=phash, thumb=thumb, id=mid, title=title, year=year, guid=guid, ext=ext.get(mid, {}), file=f, width=w,
                           height=h, codec=codec, bitrate=br, size=size, duration=dur, res=res_label(w, h)))
    c.close()
    files = [e["file"] for s in shows.values() for e in s["episodes"]] + [m["file"] for m in movies]
    exist = sum(1 for f in files if os.path.exists(f))
    return dict(shows=shows, movies=movies, loaded=time.time(),
                freshness=dict(indexed=len(files), on_disk=exist,
                               ok=not files or exist >= 0.9 * len(files)))


def snapshot(max_age=30):
    """Current snapshot; re-copies only when Plex's DB or WAL changed (checked at most every max_age s)."""
    global _sig, _snap, _checked
    with _lock:
        now = time.time()
        if _snap is not None and now - _checked < max_age:
            return _snap
        _checked = now
        sig = _signature()
        if _snap is None or sig != _sig:
            if sig[0] is None:
                # no Plex (or [plex] db_dir points elsewhere): the library falls back to the disk scan
                return dict(shows={}, movies=[], loaded=time.time(), missing=True,
                            freshness=dict(indexed=0, on_disk=0, ok=True))
            _snap, _sig = _load(), sig
        return _snap
