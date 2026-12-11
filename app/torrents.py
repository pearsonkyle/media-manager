"""Torrent search through torlink (its own sources + ~/.config/torlink indexers only), quality parsing,
best-fit scoring and "already in library" checks."""
import asyncio, glob, json, math, os, re, shutil, time
from pathlib import Path

from . import config  # noqa: F401  (puts the organizer on sys.path)
import organize as O

from . import library
from .config import CFG, TORLINK
from .naming import split_title_year

HDR = re.compile(r"\b(HDR10\+?|HDR|DV|DoVi|Dolby[ ._-]?Vision)\b", re.I)
SXE = re.compile(r"\bS(\d{1,4})(?:[ ._-]?E(\d{1,4}))?\b", re.I)
RES_RANK = {"2160p": 5, "1080p": 4, "720p": 3, "576p": 2, "540p": 2, "480p": 1, "SD": 1}
_cache = {}


class TorlinkError(Exception):
    pass


def node_bin():
    n = CFG.get("torlink", {}).get("node") or shutil.which("node")
    if n:
        return n
    found = sorted(glob.glob(os.path.expanduser("~/.nvm/versions/node/*/bin/node")))
    if found:
        return found[-1]
    raise TorlinkError("node not found (set [torlink] node = \"/path/to/node\" in config.toml)")


async def _run(query, category):
    if not TORLINK.exists():
        raise TorlinkError(f"torlink not built: {TORLINK} missing (run ./setup.sh, or set [torlink] dir in config.toml)")
    args = [node_bin(), str(TORLINK), "search", query, "--timeout", "30s"]
    if category in ("movies", "tv", "anime"):
        args += ["--category", category]
    p = await asyncio.create_subprocess_exec(*args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                             stdin=asyncio.subprocess.DEVNULL)
    try:
        out, err = await asyncio.wait_for(p.communicate(), 60)
    except asyncio.TimeoutError:
        p.kill()
        raise TorlinkError("torlink search timed out")
    try:
        return json.loads(out)
    except Exception:
        msg = (err or out).decode(errors="replace").strip().splitlines()
        raise TorlinkError("torlink: " + (msg[-1] if msg else f"exit {p.returncode}, no output"))


def parse(name):
    g = O.G(name)
    res = g.get("screen_size") or ""
    if res == "4K":
        res = "2160p"
    codec = {"H.265": "x265", "H.264": "x264"}.get(g.get("video_codec"), g.get("video_codec") or "")
    src = g.get("source") or ""
    season, episode = g.get("season"), g.get("episode")
    if isinstance(episode, list):
        episode = episode[0] if episode else None
    if season is None:                      # guessit misses some year seasons (S1930E02)
        m = SXE.search(name)
        if m:
            season, episode = int(m[1]), int(m[2]) if m[2] else None
    hdr = HDR.search(name.replace(".", " "))
    return dict(
        title=g.get("title") or "", year=g.get("year"), season=season, episode=episode,
        kind="episode" if episode is not None else "season" if season is not None else
             ("tv" if g.get("type") == "episode" else "movie"),
        res=res, codec=codec, source=src, hdr=hdr[1].upper().replace("DOLBY VISION", "DV") if hdr else "",
        low=bool(O.LOW_SOURCE.search(name.replace(".", " ").replace("-", " "))),
        complete=bool(re.search(r"\bcomplete\b", name, re.I)),
    )


def score(r, ep_count=None):
    w = CFG["bestfit"]
    q = r["q"]
    s = {"2160p": w["res_2160p"], "1080p": w["res_1080p"], "720p": w["res_720p"]}.get(q["res"], w["res_other"])
    s += {"x265": w["codec_x265"], "x264": w["codec_x264"]}.get(q["codec"], 0)
    s += {"Blu-ray": w["source_bluray"], "Web": w["source_web"], "HDTV": w["source_hdtv"]}.get(q["source"], 0)
    if q["low"]:
        s += w["low_source"]
    seeds = r.get("seeders") or 0
    s += w["seeders_log"] * math.log10(seeds + 1)
    if seeds == 0:
        s += w.get("no_seeders", -40)
    gb = (r.get("sizeBytes") or 0) / 1e9
    if q["kind"] == "movie":
        lo, hi = w["movie_ideal_gb"]
    else:
        lo, hi = w["episode_ideal_gb"]
        if q["kind"] != "episode":
            n = ep_count or max(1, r.get("numFiles") or 1)
            gb /= max(1, n)
    if gb > 0 and (gb < lo or gb > hi):
        s -= w["size_penalty"] * min(2.0, abs(math.log2(gb / (lo if gb < lo else hi))))
    if not r.get("related", True):
        s -= 200
    return round(s, 1)


def _query_title(q):
    t = SXE.split(q)[0] if SXE.search(q) else q
    t, _y = split_title_year(t.strip())
    t = re.sub(r"\b(19|20)\d\d\b\s*$", "", t).strip()
    return t


def _related(parsed_title, want):
    """Same title (not just a shared prefix: "The Matrix Reloaded" is not "The Matrix")."""
    if not want:
        return True
    a, b = O.norm(parsed_title), O.norm(want)
    if not a:
        return False
    return a == b or O.sim(a, b) >= 0.9


# ---------------------------------------------------------------- library check
def _show_for(title, year=None, tvmaze_id=None):
    lib = library.get()
    if tvmaze_id:
        key = library.tvmaze_ids().get(int(tvmaze_id))
        if key and key in lib["shows"]:
            return lib["shows"][key]
    n = library.norm(title or "")
    if not n:
        return None
    for sh in lib["shows"].values():
        if library.norm(sh["title"]) == n and (not year or not sh["year"] or abs(sh["year"] - year) <= 1):
            return sh
    return None


def _file(f):
    return dict(file=f["file"], res=f.get("res") or "", size=f.get("size"), codec=f.get("codec"))


def have_for(q, ctx):
    """What the library already has for this parsed release (or the search context)."""
    kind = q["kind"]
    if ctx.get("kind") == "movie" or (kind == "movie" and ctx.get("kind") != "tv"):
        title = ctx.get("title") or q["title"]
        year = ctx.get("year") or q["year"]
        hits = library.in_library_movie(title, year, ctx.get("tmdb_id"))
        if not hits:
            return None
        return dict(kind="movie", title=hits[0]["title"], year=hits[0]["year"], files=[_file(h) for h in hits])
    sh = _show_for(ctx.get("show") or q["title"], q.get("year"), ctx.get("tvmaze_id"))
    if not sh:
        return None
    season = q["season"] if q["season"] is not None else ctx.get("season")
    episode = q["episode"] if q["episode"] is not None else (ctx.get("episode") if q["season"] is None else None)
    out = dict(kind="tv", show=sh["title"], key=sh["key"], season=season, episode=episode)
    if season is None:
        out["episodes"] = len(sh["eps"])
        return out
    if episode is not None:
        files = sh["eps"].get((season, episode))
        if not files:
            return None
        out["files"] = [_file(f) for f in files]
        return out
    eps = {e: fs for (s, e), fs in sh["eps"].items() if s == season}
    if not eps:
        return None
    out["episodes"] = len(eps)
    out["files"] = [_file(fs[0]) for _e, fs in sorted(eps.items())[:1]]
    out["res"] = sorted({fs[0].get("res") or "?" for fs in eps.values()})
    out["size"] = sum(fs[0].get("size") or 0 for fs in eps.values())
    return out


def is_upgrade(q, have):
    if not have:
        return None
    ress = have.get("res") or [f["res"] for f in have.get("files", []) if f.get("res")]
    if not ress:
        return None
    best = max(RES_RANK.get(r, 0) for r in ress)
    return RES_RANK.get(q["res"], 0) > best


# ---------------------------------------------------------------- search
async def search(query, category="all", ctx=None):
    ctx = ctx or {}
    key = (query.strip().lower(), category)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < 600:
        raw = hit[1]
    else:
        raw = await _run(query, category)
        _cache[key] = (time.time(), raw)
    want = ctx.get("show") or ctx.get("title") or _query_title(query)
    out = []
    seen = set()
    for r in raw.get("results", []):
        h = (r.get("infoHash") or "").lower()
        if not h or h in seen:
            continue
        seen.add(h)
        q = parse(r["name"])
        rel = _related(q["title"], want)
        if rel and ctx.get("year") and q["year"] and abs(int(ctx["year"]) - q["year"]) > 1:
            rel = False
        # an episode search should not offer other episodes (season packs are fine)
        if rel and ctx.get("season") is not None and q["season"] is not None and int(ctx["season"]) != q["season"]:
            rel = False
        if rel and ctx.get("episode") is not None and q["episode"] is not None and int(ctx["episode"]) != q["episode"]:
            rel = False
        item = dict(hash=h, name=r["name"], size=r.get("sizeBytes") or 0, seeders=r.get("seeders") or 0,
                    leechers=r.get("leechers") or 0, files=r.get("numFiles"), source=r.get("source"),
                    magnet=r.get("magnet"), added=r.get("added"), q=q, related=rel, sizeBytes=r.get("sizeBytes"),
                    numFiles=r.get("numFiles"))
        item["score"] = score(item, ctx.get("ep_count"))
        item["category"] = ctx.get("category") or ("tv" if q["kind"] in ("episode", "season", "tv") else "movies")
        try:
            item["have"] = have_for(q, ctx) if rel else None
        except Exception:
            item["have"] = None
        item["upgrade"] = is_upgrade(q, item["have"])
        item.pop("sizeBytes"); item.pop("numFiles")
        out.append(item)
    out = collapse_reuploads(out)
    out.sort(key=lambda x: -x["score"])
    return dict(query=raw.get("query", query), category=raw.get("category", category),
                sources=raw.get("sources", {}), results=out)


def _name_key(name):
    return re.sub(r"[^0-9a-z\u3040-\u9fff]+", "", (name or "").lower())


def collapse_reuploads(items):
    """torlink already merges rows with the same info hash. What's left is the same release uploaded again under
    another hash: identical name, size within 2%. Keep the copy with the most seeders and count the others.
    Same name with a clearly different size stays (YTS names don't say 720p vs 1080p)."""
    keep, by_name = [], {}
    for it in sorted(items, key=lambda x: -(x.get("seeders") or 0)):
        twins = by_name.setdefault(_name_key(it["name"]), [])
        size = it.get("size") or 0
        twin = next((t for t in twins if size and t.get("size") and abs(t["size"] - size) <= 0.02 * max(t["size"], size)), None)
        if twin is not None:
            twin["copies"] = twin.get("copies", 1) + 1
            twin["leechers"] = max(twin.get("leechers") or 0, it.get("leechers") or 0)
            continue
        twins.append(it); keep.append(it)
    return keep


def magnet_hash(m):
    """btih (hex or base32) → 40-char lowercase hex."""
    mm = re.search(r"xt=urn:btih:([A-Za-z0-9]+)", m or "")
    if not mm:
        return None
    h = mm[1]
    if len(h) == 40 and re.fullmatch(r"[0-9a-fA-F]{40}", h):
        return h.lower()
    if len(h) == 32:
        import base64
        try:
            return base64.b32decode(h.upper()).hex()
        except Exception:
            return None
    return None
