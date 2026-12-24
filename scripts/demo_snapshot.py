#!/usr/bin/env python3
"""Record the API answers the static demo replays (frontend/demo-data/*.json).

Run against a running dashboard (it needs a TMDB key; torrent search needs torlink):
    .venv/bin/python scripts/demo_snapshot.py [http://127.0.0.1:8765] [--no-torrents] [--prune]
--prune deletes recorded files this run didn't refresh (old titles that left the lists).
--only-torrents re-records just the open-film torrent results.

Everything about your own library is stripped: "in library" badges, file paths, qBittorrent state.
Torrent results are recorded only for a few open-licensed films.
"""
import json, re, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
BASE = (ARGS[0] if ARGS else "http://127.0.0.1:8765").rstrip("/")
TORRENTS = "--no-torrents" not in sys.argv
ONLY_TORRENTS = "--only-torrents" in sys.argv
PRUNE = "--prune" in sys.argv
OUT = Path(__file__).resolve().parent.parent / "frontend" / "demo-data"
# Blender Foundation open movies (Creative Commons). Only results matching the title are kept.
OPEN_FILMS = ["Big Buck Bunny", "Sintel", "Tears of Steel", "Elephants Dream"]
PRIVATE = {"have", "known", "in_qbit", "upgrade", "file", "files", "folders"}


def key(path, params):
    """Same as keyOf() in frontend/src/demo.js: path without /api/, sorted non-empty params."""
    q = "&".join(f"{k}={v}" for k, v in sorted((k, str(v)) for k, v in params.items() if str(v) != ""))
    return re.sub(r"[^A-Za-z0-9]+", "_", path.removeprefix("/api/") + ("?" + q if q else "")).strip("_")[:150]


def scrub(o):
    if isinstance(o, dict):
        return {k: (False if k == "in_library" else scrub(v)) for k, v in o.items() if k not in PRIVATE}
    if isinstance(o, list):
        return [scrub(x) for x in o]
    return o


def get(path, **params):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    for attempt in range(2):
        try:
            with urllib.request.urlopen(url, timeout=150) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            err = e
            if e.code < 500:
                break           # 404 etc.: retrying won't help
            time.sleep(3)
        except Exception as e:
            err = e
            time.sleep(3)
    print(f"  skip {path} {params}: {err}", file=sys.stderr)
    return None


saved = 0
written = set()


def save(path, keep=None, **params):
    global saved
    d = get(path, **params)
    if d is None:
        return None
    if keep:
        d["results"] = [r for r in d.get("results", []) if keep(r)]
    d = scrub(d)
    name = f"{key(path, params)}.json"
    (OUT / name).write_text(json.dumps(d, separators=(",", ":")))
    written.add(name)
    saved += 1
    return d


def cards(d):
    return (d or {}).get("results", []) if isinstance(d, dict) else []


def record_lists():
    seen = []
    print("trending, providers, tvmaze lists")
    for media in ("all", "tv", "movie"):
        for win in ("week", "month"):
            for page in (1, 2):
                seen += cards(save("/api/discover/trending", media=media, window=win, page=page))
    provs = save("/api/providers") or []
    for tab in ("airing", "popular", "top", "new"):
        for en in ("true", "false"):
            save("/api/discover/tvmaze", tab=tab, english=en)
    print("streaming services")
    for p in provs:
        for media in ("tv", "movie"):
            for sort, pages in (("popularity", (1, 2)), ("rating", (1,)), ("newest", (1,))):
                for page in pages:
                    seen += cards(save("/api/discover/streaming", service=p["key"], media=media, sort=sort, page=page))
    print("anime (TMDB + AniList fallback)")
    for media in ("tv", "movie"):
        for sort in ("popularity", "rating", "newest"):
            seen += cards(save("/api/discover/anime", media=media, sort=sort, wide="false", page=1))
    for view in ("trending", "season", "next", "top", "popular"):
        for media in ("tv", "movie", "all"):
            save("/api/anilist", view=view, media=media, page=1)
    save("/api/anilist/schedule")
    print("details for", len(seen), "cards")
    movies = sorted({c["tmdb_id"] for c in seen if c.get("kind") == "movie" and c.get("tmdb_id")})
    shows = sorted({c["tmdb_id"] for c in seen if c.get("kind") == "tv" and c.get("tmdb_id") and not c.get("tvmaze_id")})
    for i in movies:
        save(f"/api/movie/{i}")
    for i in shows:
        save(f"/api/tmdb/tv/{i}/resolve")


def _words(s):
    return re.findall(r"[a-z0-9]+", s.lower())


def record_torrents():
    print("torrents for open films")
    for f in OUT.glob("torrents_*.json"):
        f.unlink()
    for q in OPEN_FILMS:
        title = [w for w in _words(q) if w != "blender"]
        save("/api/torrents/search", q=q, cat="movies",
             keep=lambda r, t=title: r.get("related") and _words(r["name"])[:len(t)] == t)


OUT.mkdir(parents=True, exist_ok=True)
if not ONLY_TORRENTS:
    record_lists()
if TORRENTS:
    record_torrents()
if PRUNE:
    for f in OUT.glob("*.json"):
        if f.name not in written and not f.name.startswith("_") and (TORRENTS or not f.name.startswith("torrents_")):
            f.unlink()
(OUT / "_meta.json").write_text(json.dumps({"recorded": int(time.time()), "open_films": OPEN_FILMS}))
print(f"saved {saved} files to {OUT}")
