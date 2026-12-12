"""Posters for your own library, from the copies Plex already keeps on this computer.

Thumbnails are stored in the dashboard's cache, so they keep showing if TMDB, TVmaze or their image hosts are down.
Only Plex metadata ids come from the browser: paths are always worked out here."""
import hashlib, os
from pathlib import Path

from .config import CACHE, PLEX_DB_DIR
from . import plex

DIR = CACHE / "posters"
PLEX = PLEX_DB_DIR.parent.parent                 # ".../Plex Media Server"
SIZES = {"sm": 342, "lg": 780}
KINDS = {"movie": ("movies", "Movies"), "show": ("shows", "TV Shows")}


def _entry(kind, pid):
    snap = plex.snapshot()
    if kind == "show":
        return snap["shows"].get(pid)
    by_id = snap.get("movies_by_id")
    if by_id is None:
        by_id = snap["movies_by_id"] = {m["id"]: m for m in snap["movies"]}
    return by_id.get(pid)


def source(kind, entry):
    """Plex's own poster file for a movie/show, or None."""
    guid_hash, ref = entry.get("hash") or "", entry.get("thumb") or ""
    scheme, sep, rel = ref.partition("://")
    if len(guid_hash) < 2 or not sep:
        return None
    bundle = PLEX / "Metadata" / KINDS[kind][1] / guid_hash[0] / f"{guid_hash[1:]}.bundle"
    if scheme == "metadata":
        cands = [bundle / "Contents" / "_combined" / rel, bundle / "Contents" / "_stored" / rel]
    elif scheme == "upload":
        cands = [bundle / "Uploads" / rel]
    elif scheme == "media":
        cands = [PLEX / "Media" / "localhost" / rel]
    else:                                        # a remote URL: use whatever Plex downloaded for this title
        cands = sorted((bundle / "Contents" / "_combined" / "posters").glob("*"))
    for p in cands:
        real = Path(os.path.realpath(p))
        if real.is_file() and Path(os.path.realpath(PLEX)) in real.parents:
            return real
    return None


def _cached(kind, pid, ref, size):
    return DIR / f"{kind}-{pid}-{hashlib.sha1(ref.encode()).hexdigest()[:10]}-{size}.jpg"


def thumbnail(kind, pid, size="sm"):
    """Path of the stored thumbnail, making it from Plex's file if needed. None if there is nothing to show."""
    entry = _entry(kind, pid) if kind in KINDS and size in SIZES else None
    if not entry:
        return None
    out = _cached(kind, pid, entry.get("thumb") or "", size)
    if out.exists():
        return out
    src = source(kind, entry)
    if not src:
        return None
    from PIL import Image
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        with Image.open(src) as im:
            im = im.convert("RGB")
            im.thumbnail((SIZES[size], SIZES[size] * 2))
            tmp = out.with_suffix(f".{os.getpid()}.{id(im)}.tmp")
            im.save(tmp, "JPEG", quality=82)
        os.replace(tmp, out)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    return out


def url(kind, pid, size="sm"):
    """Local poster URL, or None so the caller keeps the online one."""
    if pid is None:
        return None
    entry = _entry(kind, pid)
    if not entry:
        return None
    ref = entry.get("thumb") or ""
    if not _cached(kind, pid, ref, size).exists() and not source(kind, entry):
        return None
    return f"/api/library/poster/{kind}/{pid}?size={size}&v={hashlib.sha1(ref.encode()).hexdigest()[:8]}"


def show_url(key, size="sm"):
    """For a library key ("plex:123"); folders Plex doesn't know ("dir:...") have no poster."""
    scheme, _, pid = (key or "").partition(":")
    return url("show", int(pid), size) if scheme == "plex" and pid.isdigit() else None


def warm():
    """Store every library thumbnail ahead of time."""
    snap = plex.snapshot()
    for pid in list(snap["shows"]):
        thumbnail("show", pid)
    for m in list(snap["movies"]):
        thumbnail("movie", m["id"])
