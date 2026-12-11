"""What I have: Plex DB ∪ files on disk, grouped per show; TVmaze mapping; completeness."""
import asyncio, datetime, json, os, re, threading, time
from pathlib import Path
from . import plex, store, tvmaze
from .config import CFG
from .naming import O, parse_ep, in_extras_dir, split_title_year

TV = Path(CFG["paths"]["tv"])
MOVIES = Path(CFG["paths"]["movies"])
_lock = threading.Lock()
_index = None
_building = False


def norm(s):
    return O.norm(s or "")


def mounted():
    """The media drive is mounted (unmounted, /mnt/media is an empty mount point)."""
    return MOVIES.is_dir() and TV.is_dir()


def _overrides():
    try:
        return json.loads((O.OVERRIDES).read_text())
    except Exception:
        return {}


def _scan_tv():
    """{top_folder: [(path, season, [eps])]} for video files on disk (extras folders skipped)."""
    out = {}
    if not TV.is_dir():
        return out
    for top in sorted(os.listdir(TV)):
        tdir = TV / top
        if not tdir.is_dir() or top.startswith("."):
            continue
        files = []
        for dp, dns, fns in os.walk(tdir):
            rel = Path(dp).relative_to(tdir).parts
            if in_extras_dir(rel):
                dns[:] = []
                continue
            dns[:] = [d for d in dns if not O.OPAQUE_DIR.search(d)]
            for f in fns:
                p = Path(dp) / f
                if p.suffix.lower() not in O.VIDEO or re.search(r"(^|[ ._-])sample([ ._-]|$)", p.stem, re.I):
                    continue
                r = parse_ep(p, tdir)
                if r:
                    files.append((p, r[0], r[1]))
        if files:
            out[top] = files
    return out


def build():
    """Build the library index (blocking: Plex copy + disk walk)."""
    if not mounted():
        # don't index an empty mount point; built=0 makes the next call try again
        return dict(shows={}, movies=[], built=0, stale_plex_files=0, plex_freshness={}, unmounted=True)
    snap = plex.snapshot()
    O.SEASON1_SHOWS.update(_overrides().get("season1_numbering", []))
    disk = _scan_tv()
    shows = {}
    by_file = {}
    stale = 0
    for s in snap["shows"].values():
        key = f"plex:{s['id']}"
        sh = dict(key=key, title=s["title"], year=s["year"], ext=s["ext"], plex_id=s["id"], folders=set(), eps={})
        for e in s["episodes"]:
            if not os.path.exists(e["file"]):
                stale += 1
                continue
            p = Path(e["file"])
            if p.is_relative_to(TV) and len(p.relative_to(TV).parts) > 1:
                sh["folders"].add(p.relative_to(TV).parts[0])
            if e["season"] is None or e["episode"] is None:
                continue
            f = dict(file=e["file"], res=e["res"], codec=e["codec"], size=e["size"], bitrate=e["bitrate"],
                     width=e["width"], height=e["height"], duration=e["duration"], in_plex=True)
            sh["eps"].setdefault((e["season"], e["episode"]), [])
            if not any(x["file"] == f["file"] for x in sh["eps"][(e["season"], e["episode"])]):
                sh["eps"][(e["season"], e["episode"])].append(f)
            by_file[e["file"]] = key
        if sh["eps"]:
            shows[key] = sh
    folder_owner = {}
    for sh in shows.values():
        for fo in sh["folders"]:
            folder_owner.setdefault(fo, sh["key"])
    by_name = {}
    for sh in shows.values():
        by_name.setdefault(norm(sh["title"]), []).append(sh)
    # disk files Plex doesn't know (or hasn't scanned yet)
    for top, files in disk.items():
        owner = folder_owner.get(top)
        if owner is None:
            t, y = split_title_year(top)
            cands = [s for s in by_name.get(norm(t), []) if not y or not s["year"] or abs(s["year"] - y) <= 1]
            if cands:
                owner = cands[0]["key"]
            else:
                owner = f"dir:{top}"
                if owner not in shows:
                    shows[owner] = dict(key=owner, title=t, year=y, ext={}, plex_id=None, folders={top}, eps={})
                    by_name.setdefault(norm(t), []).append(shows[owner])
        sh = shows[owner]
        sh["folders"].add(top)
        for p, s, eps in files:
            if str(p) in by_file:
                continue
            for e in eps:
                lst = sh["eps"].setdefault((s, e), [])
                if not any(x["file"] == str(p) for x in lst):
                    lst.append(dict(file=str(p), res="", codec=None, size=_size(p), in_plex=False))
    # movies
    movies = []
    seen_dirs = set()
    for m in snap["movies"]:
        if os.path.exists(m["file"]):
            movies.append(dict(m, in_plex=True))
            p = Path(m["file"])
            if p.is_relative_to(MOVIES):
                seen_dirs.add(p.relative_to(MOVIES).parts[0])
    if MOVIES.is_dir():
        for top in os.listdir(MOVIES):
            if top in seen_dirs or not (MOVIES / top).is_dir():
                continue
            t, y = split_title_year(top)
            if y:
                vids = [f for f in os.listdir(MOVIES / top) if Path(f).suffix.lower() in O.VIDEO]
                if vids:
                    f = MOVIES / top / vids[0]
                    movies.append(dict(id=None, title=t, year=y, ext={}, file=str(f), res="", codec=None,
                                       size=_size(f), in_plex=False))
    return dict(shows=shows, movies=movies, built=time.time(), stale_plex_files=stale,
                plex_freshness=snap["freshness"])


def _size(p):
    try:
        return p.stat().st_size
    except OSError:
        return None


def get(max_age=300):
    """Library index, rebuilt in the background when older than max_age (first call blocks)."""
    global _index, _building
    if _index is None:
        with _lock:
            if _index is None:
                _index = build()
        return _index
    if time.time() - _index["built"] > max_age and not _building:
        _building = True

        def run():
            global _index, _building
            try:
                _index = build()
            finally:
                _building = False
        threading.Thread(target=run, daemon=True).start()
    return _index


def invalidate():
    if _index:
        _index["built"] = 0


# ---------------------------------------------------------------- TVmaze mapping
async def resolve(sh):
    """TVmaze id for a library show: exact via tvdb/imdb ids, else name + year. Cached in show_map."""
    r = store.db().execute("select tvmaze_id from show_map where key=?", (sh["key"],)).fetchone()
    if r:
        return r[0]
    tid = None
    try:
        hit = await tvmaze.lookup(sh["ext"].get("tvdb"), sh["ext"].get("imdb"))
        if hit:
            tid = hit["id"]
        else:
            name, y = split_title_year(sh["title"])
            year = sh["year"] or y
            name = re.sub(r"\s*\((?:US|UK)\)$", "", name)
            res = await tvmaze.search(name.replace(" - ", " "))
            exact = [s for s in res if norm(s["name"]) == norm(name)]
            for s in exact:
                py = (s.get("premiered") or "")[:4]
                if not year or (py and abs(int(py) - year) <= 1):
                    tid = s["id"]
                    break
    except tvmaze.TVmazeError:
        return None           # don't cache failures
    c = store.db()
    c.execute("insert or replace into show_map values (?,?,?,?)", (sh["key"], tid, sh["title"], time.time()))
    c.commit()
    return tid


def tvmaze_ids():
    """{tvmaze_id: show_key} for shows already resolved."""
    idx = get()
    rows = store.db().execute("select key, tvmaze_id from show_map where tvmaze_id is not null").fetchall()
    return {r[1]: r[0] for r in rows if r[0] in idx["shows"]}


def in_library_show(card):
    """Match a TVmaze show card against the library."""
    ids = tvmaze_ids()
    if card["id"] in ids:
        return ids[card["id"]]
    y = int(card["year"]) if card.get("year") else None
    for sh in get()["shows"].values():
        if norm(sh["title"]) == norm(card["name"]) and (not y or not sh["year"] or abs(sh["year"] - y) <= 1):
            return sh["key"]
    return None


def in_library_tmdb_tv(tmdb_id, title, year):
    for sh in get()["shows"].values():
        if str(sh["ext"].get("tmdb") or "") == str(tmdb_id):
            return sh["key"]
    y = int(year) if year else None
    for sh in get()["shows"].values():
        if norm(sh["title"]) == norm(title) and (not y or not sh["year"] or abs(sh["year"] - y) <= 1):
            return sh["key"]
    return None


def in_library_movie(title, year, tmdb_id=None):
    hits = []
    for m in get()["movies"]:
        if tmdb_id and str(m["ext"].get("tmdb") or "") == str(tmdb_id):
            hits.append(m)
        elif tmdb_id and m["ext"].get("tmdb"):
            continue                       # both have TMDB ids and they differ: different film
        elif norm(m["title"]) == norm(title) and (not year or not m["year"] or abs(m["year"] - year) <= 1):
            hits.append(m)
    return hits


# ---------------------------------------------------------------- completeness
DOUBLE_HINT = re.compile(r"\bparts?\s*1\s*(?:-|&|and|\+)\s*2\b|\(1\s*(?:-|&)\s*2\)", re.I)


def _aired(ep, show_status, today):
    ad = ep.get("airdate") or ""
    if ad:
        return ad <= today
    return show_status == "Ended"


def _ftitle(f):
    m = re.search(r" - S\d+E\d+(?:-E\d+)* - (.+)$", Path(f["file"]).stem)
    return m.group(1) if m else Path(f["file"]).stem


async def completeness(sh, specials=False):
    tid = await resolve(sh)
    out = dict(key=sh["key"], title=sh["title"], year=sh["year"], tvmaze_id=tid, folders=sorted(sh["folders"]),
               in_plex=sh["plex_id"] is not None, have=len({k for k in sh["eps"] if k[0] != 0}))
    if not tid:
        out.update(error="no TVmaze match", seasons=[])
        return out
    full = await tvmaze.show_full(tid)
    today = datetime.date.today().isoformat()
    status = full.get("status")
    out["show"] = tvmaze.card(full)
    eps = [e for e in full["_embedded"]["episodes"] if e.get("number") is not None]
    seasons = {}
    for e in eps:
        s = e["season"]
        d = seasons.setdefault(s, dict(season=s, aired=0, have=0, missing=[], upcoming=0, episodes=[]))
        files = sh["eps"].get((s, e["number"]), [])
        note = None
        if not files:
            prev = sh["eps"].get((s, e["number"] - 1), [])
            if prev and DOUBLE_HINT.search(_ftitle(prev[0])):
                files, note = prev, f"inside {Path(prev[0]['file']).name} (double episode named as single - rename to E{e['number']-1:02d}-E{e['number']:02d})"
        aired = _aired(e, status, today)
        st = "have" if files else ("missing" if aired else "upcoming")
        if aired:
            d["aired"] += 1
        else:
            d["upcoming"] += 1
        if files:
            d["have"] += 1
        elif aired:
            d["missing"].append(e["number"])
        d["episodes"].append(dict(number=e["number"], name=e["name"], airdate=e.get("airdate"), status=st,
                                  runtime=e.get("runtime"), files=files, note=note))
    # library episodes TVmaze doesn't list (other ordering / numbering)
    tv_keys = {(e["season"], e["number"]) for e in eps}
    extra = sorted(k for k in sh["eps"] if k not in tv_keys and k[0] != 0)
    for s, n in extra:
        d = seasons.setdefault(s, dict(season=s, aired=0, have=0, missing=[], upcoming=0, episodes=[]))
        d["episodes"].append(dict(number=n, name=_ftitle(sh["eps"][(s, n)][0]), airdate=None, status="extra",
                                  files=sh["eps"][(s, n)]))
    if specials:
        sp = [e for e in await tvmaze.episodes_with_specials(tid) if e.get("number") is None]
        mine = [(k, f) for k, fs in sh["eps"].items() if k[0] == 0 for f in fs]
        d = dict(season=0, aired=0, have=0, missing=[], upcoming=0, episodes=[], specials=True)
        used = set()
        for e in sp:
            hit = next(((k, f) for k, f in mine if k not in used and O.titles_match(_ftitle(f), e["name"])), None)
            aired = _aired(e, status, today)
            d["aired"] += aired
            if hit:
                used.add(hit[0])
                d["have"] += 1
            elif aired:
                d["missing"].append(e["name"])
            d["episodes"].append(dict(number=None, name=e["name"], airdate=e.get("airdate"),
                                      status="have" if hit else ("missing" if aired else "upcoming"),
                                      files=[hit[1]] if hit else []))
        for k, f in mine:
            if k not in used:
                d["episodes"].append(dict(number=k[1], name=_ftitle(f), airdate=None, status="extra", files=[f]))
        seasons[0] = d
    elif any(k[0] == 0 for k in sh["eps"]):
        out["specials_on_disk"] = len({k for k in sh["eps"] if k[0] == 0})
    for d in seasons.values():
        d["episodes"].sort(key=lambda x: (x["number"] is None, x["number"] or 0, x["airdate"] or ""))
    out["seasons"] = [seasons[k] for k in sorted(seasons)]
    reg = [d for d in out["seasons"] if d["season"] != 0 or specials]
    out["aired"] = sum(d["aired"] for d in reg)
    out["missing"] = sum(len(d["missing"]) for d in reg)
    out["have_aired"] = sum(d["have"] for d in reg)
    out["status"] = status
    mine_seasons = {k[0] for k in sh["eps"] if k[0]}
    tvm_seasons = {d["season"] for d in out["seasons"] if d["aired"]}
    if mine_seasons and tvm_seasons and not (mine_seasons & tvm_seasons):
        out["warning"] = (f"season numbering differs (library {sorted(mine_seasons)[:4]}..., TVmaze "
                          f"{sorted(tvm_seasons)[:4]}...) - can't compare episode by episode")
        out["missing"] = None
        for d in out["seasons"]:
            d["missing"] = []
    return out


async def all_completeness(specials=False, concurrency=4):
    idx = get()
    sem = asyncio.Semaphore(concurrency)

    async def one(sh):
        async with sem:
            try:
                return await completeness(sh, specials)
            except Exception as e:
                return dict(key=sh["key"], title=sh["title"], year=sh["year"], error=str(e), seasons=[])
    return await asyncio.gather(*(one(sh) for sh in idx["shows"].values()))
