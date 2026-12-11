#!/usr/bin/env python3
"""Plan, apply and undo a cleanup of a Plex media drive.

    organize.py plan   -> writes out/plan.tsv + out/report.md (touches nothing)
    organize.py apply  -> executes out/plan.tsv, journaling to out/journal.jsonl
    organize.py undo   -> reverses the moves in out/journal.jsonl (deletions are permanent)
    organize.py undo --last -> reverses only the most recent apply run

Layout produced:
    Movies/Title (Year)/Title (Year).ext
    TV Shows/Show (Year)/Season 01/Show (Year) - S01E02 - Episode Title.ext
    TV Shows/Show (Year)/Season 00/...                 (specials)
    .../<Plex extras folder>/<name>.ext              (Behind The Scenes, Deleted Scenes, Featurettes, Interviews,
                                                      Scenes, Shorts, Trailers, Other)

Identity comes from Plex's own database where Plex matched the file, otherwise from
filename parsing (custom TV patterns first, then guessit). Duplicates are only marked for
deletion when identity is solid and running times agree; anything doubtful goes to REVIEW.
"""
import collections, difflib, json, os, re, shutil, sqlite3, sys, unicodedata
from pathlib import Path

import guessit

# Paths come from the environment (media-dashboard sets them from config.toml); defaults suit a stock Plex box.
ROOT = Path(os.environ.get("MEDIA_ROOT", "/mnt/media"))
MOVIES = Path(os.environ.get("MEDIA_MOVIES", ROOT / "Movies"))
TV = Path(os.environ.get("MEDIA_TV", ROOT / "TV Shows"))
PLEX_DB_DIR = Path(os.environ.get("PLEX_DB_DIR", "/var/lib/plexmediaserver/Library/Application Support/"
                                                 "Plex Media Server/Plug-in Support/Databases"))
HERE = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("ORGANIZER_DATA", HERE))   # holds out/ (plans, journal, caches) and overrides.json
OUT = DATA_DIR / "out"
OVERRIDES = DATA_DIR / "overrides.json"

VIDEO = {".mkv", ".mp4", ".avi", ".m4v", ".mpg", ".mpeg", ".mov", ".wmv", ".ts", ".webm", ".flv", ".divx"}
SUBS = {".srt", ".sub", ".idx", ".ass", ".ssa", ".vtt", ".smi"}
JUNK = {".txt", ".nfo", ".torrent", ".jpg", ".jpeg", ".png", ".gif", ".ico", ".svg", ".html", ".htm",
        ".js", ".css", ".url", ".website", ".yify", ".log", ".parts", ".sfv", ".md5", ".exe", ".lnk"}
JUNK_NAMES = {"thumbs.db", ".ds_store", "desktop.ini"}
EXTRAS_WORDS = re.compile(r"\b(extras?|featurettes?|behind[ ._-]the[ ._-]scenes|bonus|special[ ._-]features|"
                          r"deleted[ ._-]scenes|interviews?|commentar(y|ies)|bloopers|gag[ ._-]reel|trailers?|"
                          r"early[ ._-]cuts|audiobooks?|xtras|dvd[ ._-]?extras?\d*|making[ ._-]of)\b", re.I)
# Plex's own extras folder names (anything else, e.g. "Extras", is ignored by Plex)
PLEX_EXTRAS = ["Behind The Scenes", "Deleted Scenes", "Featurettes", "Interviews", "Scenes", "Shorts", "Trailers",
               "Other"]
EXTRA_MAP = [(re.compile(r"behind[ ._-]?the[ ._-]?scenes|making[ ._-]?of", re.I), "Behind The Scenes"),
             (re.compile(r"deleted[ ._-]?scenes?", re.I), "Deleted Scenes"),
             (re.compile(r"featurettes?", re.I), "Featurettes"),
             (re.compile(r"interviews?", re.I), "Interviews"),
             (re.compile(r"trailers?|teasers?", re.I), "Trailers"),
             (re.compile(r"\bshorts?\b", re.I), "Shorts"),
             (re.compile(r"\bscenes?\b", re.I), "Scenes")]


def plex_extra_folder(parts, stem):
    """The Plex extras folder for an extra: keep a valid one it's already in, else map by keywords, else Other."""
    for d in reversed(parts):
        for x in PLEX_EXTRAS:
            if d.lower() == x.lower():
                return x
    text = " ".join(list(parts) + [stem]).replace(".", " ").replace("_", " ")
    for rx, folder in EXTRA_MAP:
        if rx.search(text):
            return folder
    return "Other"


LOW_SOURCE = re.compile(r"\b(cam|camrip|hdcam|ts|telesync|hdts|tc|telecine|workprint|scr|screener|dcprip|hdrip[ ._-]?ts)\b", re.I)
# Bundles we never reach into.
OPAQUE_DIR = re.compile(r"(\.ite$|^VIDEO_TS$|^AUDIO_TS$|^BDMV$)", re.I)
LANGS = {"jp": "ja", "english": "en", "eng": "en", "en": "en", "spanish": "es", "spa": "es", "es": "es", "español": "es",
         "french": "fr", "fre": "fr", "fra": "fr", "fr": "fr", "german": "de", "ger": "de", "deu": "de", "de": "de",
         "italian": "it", "ita": "it", "it": "it", "portuguese": "pt", "por": "pt", "pt": "pt", "brazilian": "pt-BR",
         "japanese": "ja", "jpn": "ja", "ja": "ja", "chinese": "zh", "chi": "zh", "zho": "zh", "zh": "zh",
         "russian": "ru", "rus": "ru", "ru": "ru", "dutch": "nl", "dut": "nl", "nl": "nl", "korean": "ko",
         "kor": "ko", "arabic": "ar", "ara": "ar", "hindi": "hi", "swedish": "sv", "norwegian": "no",
         "danish": "da", "finnish": "fi", "polish": "pl", "turkish": "tr", "greek": "el", "hebrew": "he"}


# ---------------------------------------------------------------- helpers
def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    s = re.sub(r"^(the|a|an) ", "", s)
    return s.replace(" ", "")


def titled(t, y):
    t = re.sub(r"\s*\(\d{4}\)$", "", t or "").strip()
    return safe(f"{t} ({y})" if y else t)


def safe(s):
    """Make a string legal and tidy as an exFAT filename component."""
    s = unicodedata.normalize("NFC", s)
    s = re.sub(r"\s*:\s*", " - ", s)
    s = re.sub(r'[\\/*?"<>|]', "", s)
    s = re.sub(r"\s+", " ", s).strip().rstrip(". ")
    return s[:150].rstrip(". ")


def one(x):
    """guessit sometimes returns lists; take the first value."""
    return x[0] if isinstance(x, list) else x


def G(s, opts=None):
    g = guessit.guessit(s, opts or {})
    return {k: (v if k == "episode" else one(v)) for k, v in g.items()}


def sim(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def rel(p):
    return str(p.relative_to(ROOT))


def load_overrides():
    if OVERRIDES.exists():
        return json.loads(OVERRIDES.read_text())
    return {}


# ---------------------------------------------------------------- plex
def plex_snapshot():
    """Copy the live DB (+WAL) aside and read it, so Plex is never locked."""
    snap = OUT / "plexdb"
    snap.mkdir(parents=True, exist_ok=True)
    for suf in ("", "-wal", "-shm"):
        src = PLEX_DB_DIR / f"com.plexapp.plugins.library.db{suf}"
        if src.exists():
            shutil.copy2(src, snap / src.name)
    db = sqlite3.connect(snap / "com.plexapp.plugins.library.db")
    rows = db.execute("""
        select p.file, mi.metadata_type, mi.title, mi.year, mi.guid, mi."index",
               se."index", sh.title, sh.year, sh.guid,
               m.width, m.height, m.video_codec, m.duration, m.bitrate, p.size
        from media_parts p
        join media_items m on m.id = p.media_item_id
        join metadata_items mi on mi.id = m.metadata_item_id
        left join metadata_items se on se.id = mi.parent_id and mi.metadata_type = 4
        left join metadata_items sh on sh.id = se.parent_id
        where m.deleted_at is null and p.file <> ''""").fetchall()
    out = collections.defaultdict(list)
    for r in rows:
        out[r[0]].append(dict(zip(
            "file type title year guid index season show show_year show_guid width height codec duration bitrate size".split(),
            r)))
    return out


def real_guid(g):
    return bool(g) and g.startswith(("plex://", "com.plexapp.agents.imdb", "com.plexapp.agents.themoviedb",
                                     "com.plexapp.agents.thetvdb", "tmdb://", "tvdb://", "imdb://"))


# ---------------------------------------------------------------- parsing
EP_PATTERNS = [
    # year-based seasons: S1930E02 (Looney Tunes style)
    re.compile(r"\bS(?P<s>(?:19|20)\d{2})[ ._-]?E(?P<e>\d{1,3})(?P<more>(?:[ ._-]?-?[ ._-]?E\d{1,3})*)(?P<part>[ab])?(?![0-9])", re.I),
    # S01E01, S01E01E02, S01E01-E02, S01E014, s1e1
    re.compile(r"\bS(?P<s>\d{1,2})[ ._-]?E(?P<e>\d{1,3})(?P<more>(?:[ ._-]?-?[ ._-]?E\d{1,3})*)(?P<part>[ab])?(?![0-9])", re.I),
    # compact with a show abbreviation: RCS2E1 (Robot Chicken)
    re.compile(r"(?<![A-Za-z0-9])[A-Z]{1,4}S(?P<s>\d{1,2})E(?P<e>\d{1,3})(?P<part>[ab])?(?![0-9])"),
    # Season 4 - Episode 6
    re.compile(r"\bSeason[ ._-]*(?P<s>\d{1,2})[ ._-]*-?[ ._-]*Episode[ ._-]*(?P<e>\d{1,3})(?P<part>[ab])?\b", re.I),
    # [10x02], 1x03a, 10x02-03
    re.compile(r"(?<![0-9])(?P<s>\d{1,2})x(?P<e>\d{2,3})(?P<more>(?:-\d{2,3})*)(?P<part>[ab])?(?![0-9])", re.I),
    # BBC style: Series.2.1of4
    re.compile(r"\bSeries[ ._-]?(?P<s>\d{1,2})[ ._-]+(?P<e>\d{1,2})of\d{1,2}\b", re.I),
    # 1e01a (Ren & Stimpy)
    re.compile(r"^(?P<s>\d{1,2})e(?P<e>\d{2,3})(?P<part>[ab])?(?![0-9])", re.I),
]


def season_from_dirs(parts):
    for d in reversed(parts):
        m = re.fullmatch(r"(?:season|series)[ ._-]*((?:19|20)\d{2})", d, re.I) or \
            re.fullmatch(r"(?:season|series|s)[ ._-]*0*(\d{1,2})", d, re.I) or re.fullmatch(r"(\d{1,2})", d)
        if m:
            return int(m.group(1))
        if re.fullmatch(r"specials?", d, re.I):
            return 0
    return None


SEASON1_SHOWS = set()


def parse_episode(path, show_dir):
    """Return (season, [episodes], part, title_hint) or None."""
    stem = path.stem
    if show_dir.name in SEASON1_SHOWS:          # single-season shows numbered "Part 3", "Episode 3"
        m = re.match(r"^(?:part|episode|ep|chapter)?[ ._-]*(?P<e>\d{1,3})\b[ ._-]*(?P<t>.*)$", stem, re.I)
        if m:
            return 1, [int(m.group("e"))], None, m.group("t")
    subdirs = path.relative_to(show_dir).parts[:-1]
    for pat in EP_PATTERNS:
        m = pat.search(stem)
        if m:
            s, e = int(m.group("s")), int(m.group("e"))
            eps = [e]
            more = m.groupdict().get("more") or ""
            eps += [int(x) for x in re.findall(r"\d{1,3}", more)]
            if len(eps) == 2 and eps[1] > eps[0] + 1:      # E01-E04 style range
                eps = list(range(eps[0], eps[1] + 1))
            part = m.groupdict().get("part")
            hint = re.sub(r"^[\s\]\)._-]+", "", stem[m.end():])
            return s, eps, part, hint
    dseason = season_from_dirs(subdirs)
    if dseason is not None:
        m = re.match(r"^(?:Episode|Ep|E)[ ._-]*(?P<e>\d{1,3})(?P<part>[ab])?\b[\s._-]*(?P<t>.*)$", stem, re.I)
        if m:
            return dseason, [int(m.group("e"))], m.group("part"), m.group("t")
        # doug413 / show 0413: trailing digits whose prefix is the season folder number
        for m in re.finditer(r"(?:^|(?<=[\s._-])|(?<=[a-wyzA-WYZ]))(?P<n>\d{3,4})(?P<part>[ab])?(?=[\s._\-\[(]|$)", stem):
            n = m.group("n")
            cut = len(n) - 2
            if n in ("264", "265", "720", "480", "1080", "2160"):
                continue
            if int(n[:cut]) == dseason and int(n[cut:]) > 0:
                eps, rest = [int(n[cut:])], stem[m.end():]
                m2 = re.match(r"\s*-\s*(\d{3,4})(?=[\s._-]|$)", rest)
                if m2 and m2.group(1)[:-2] == n[:cut] and int(m2.group(1)[-2:]) == eps[0] + 1:
                    eps.append(eps[0] + 1)
                    rest = rest[m2.end():]
                return dseason, eps, m.group("part"), rest
    return None


def loose_title(path, *prefixes):
    """Whatever title text the filename carries, with numbering, show name and release junk removed."""
    t = re.sub(r"\[.*?\]|\((?!\d\))[^)]*\)", "", path.stem)
    for pre in prefixes:
        pre = re.sub(r" \(\d{4}\)$", "", pre)
        t = re.sub(r"^\s*" + re.escape(pre) + r"[\s._-]*", "", t, flags=re.I)
        t = re.sub(r"^\s*" + re.escape(pre).replace("\\ ", "[ ._]") + r"[\s._-]*", "", t, flags=re.I)
    t = re.sub(r"\bS\d{1,2}[ ._-]?E\d{1,3}(?:[-E]+\d{1,3})*[ab]?|\b\d{1,2}x\d{2,3}[ab]?|"
               r"^(?:episode|ep|part|chapter)?[ ._-]*\d{1,4}[ab]?\b", " ", t, flags=re.I)
    return clean_hint(t)


def titles_match(a, b):
    na, nb = norm(a), norm(b)
    return sim(a, b) >= 0.6 or (na and nb and (na in nb or nb in na))


def clean_hint(h):
    """Turn leftover filename text into an episode title, or '' if it looks like release junk."""
    if not h:
        return ""
    h = re.sub(r"\[.*?\]|\((?:doc|aired[^)]*|dual[^)]*)\)", "", h, flags=re.I)
    h = re.sub(r"^[\s\]\)._-]+", "", h).strip(" ._-")
    if not h:
        return ""
    if " " not in h:
        h = re.sub(r"[._]", " ", h)
    junk = re.compile(r"\b(1080p|720p|480p|2160p|x26[45]|h ?26[45]|hevc|xvid|divx|web|webrip|web-dl|bluray|brrip|"
                      r"bdrip|hdtv|dvdrip|aac|ac3|dd5|eng subs?|subs|proper|repack|internal)\b", re.I)
    m = junk.search(h)
    if m:
        h = h[:m.start()]
    h = re.sub(r"\b(19|20)\d\d\s*$", "", h).strip(" -._(")
    return safe(h) if len(h) > 3 else ""


# ---------------------------------------------------------------- TVmaze (episode lists)
_tvm = {}


TVMAZE_TTL = 7 * 86400          # episode lists refresh weekly (running shows get new episodes)
TVMAZE_EMPTY_TTL = 86400         # "not found" is retried daily


def tvmaze_episodes(show):
    """Episode list for 'Show (Year)' from TVmaze's public API, cached on disk. Only the show name is sent.
    Failed lookups are not cached; empty results expire after a day, episode lists after a week."""
    import time, urllib.parse, urllib.request
    if show in _tvm:
        return _tvm[show]
    cache = OUT / "tvmaze" / (norm(show) + ".json")
    if cache.exists():
        d = json.loads(cache.read_text())
        eps, ts = (d["eps"], d["ts"]) if isinstance(d, dict) else (d, cache.stat().st_mtime)   # old format: a list
        if time.time() - ts < (TVMAZE_TTL if eps else TVMAZE_EMPTY_TTL):
            _tvm[show] = eps
            return eps
    m = re.match(r"^(.*?)(?: \((\d{4})\))?$", show)
    name, year = m.group(1), m.group(2)
    name = re.sub(r"\s*\((?:US|UK)\)$", "", name)
    eps = []
    try:
        q = urllib.parse.quote(name.replace(" - ", " "))
        res = json.load(urllib.request.urlopen(f"https://api.tvmaze.com/search/shows?q={q}", timeout=20))
        for r in res:
            sh = r["show"]
            py = (sh.get("premiered") or "")[:4]
            if norm(sh["name"]) == norm(name) and (not year or (py and abs(int(py) - int(year)) <= 1)):
                eps = json.load(urllib.request.urlopen(
                    f"https://api.tvmaze.com/shows/{sh['id']}/episodes?specials=1", timeout=20))
                eps = [{"season": e["season"], "number": e["number"], "name": e["name"]} for e in eps
                       if e.get("number") is not None]
                break
    except Exception as e:
        print(f"tvmaze lookup failed for {show}: {e} (not cached; will retry)", file=sys.stderr)
        if cache.exists():                       # keep using the stale copy rather than nothing
            d = json.loads(cache.read_text())
            _tvm[show] = d["eps"] if isinstance(d, dict) else d
        else:
            _tvm[show] = []
        return _tvm[show]
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"ts": time.time(), "eps": eps}))
    _tvm[show] = eps
    return eps


def tvmaze_match(show, path, show_dir):
    """Match a file to an episode by its title. Must be a near-exact, unambiguous hit."""
    eps = tvmaze_episodes(show)
    if not eps:
        return None
    stem = re.sub(r"\[.*?\]|\(.*?\)", "", path.stem)
    showname = re.sub(r" \(\d{4}\)$", "", show)
    for pre in (showname, show_dir.name):
        stem = re.sub(r"^" + re.escape(pre) + r"\s*-?\s*", "", stem, flags=re.I)
    cands = {stem, re.sub(r"^(?:episode|ep|part)?[ ._-]*\d{1,3}[ ._-]+", "", stem, flags=re.I)}
    season_hint = season_from_dirs(path.relative_to(show_dir).parts[:-1])
    best = []
    for c in cands:
        nc = norm(c)
        if len(nc) < 4:
            continue
        for e in eps:
            ne = norm(e["name"])
            if not ne:
                continue
            r = 1.0 if nc == ne or _title_key(c) == _title_key(e["name"]) else \
                difflib.SequenceMatcher(None, nc, ne).ratio()
            best.append((r, e["season"], e["number"], e["name"]))
    if not best:
        return absolute_match(eps, stem, season_hint)
    best.sort(reverse=True)
    top = best[0]
    others = [b for b in best if (b[1], b[2]) != (top[1], top[2])]
    if top[0] == 1.0:
        if others and others[0][0] == 1.0:          # two episodes with the same title
            return None
    elif top[0] < 0.92 or (others and others[0][0] > 0.85):
        return absolute_match(eps, stem, season_hint)
    if season_hint is not None and season_hint != top[1]:
        return None
    return top[1], [top[2]], None, top[3]


def _title_key(t):
    """'The Cat and the Claw Part 2' and 'The Cat and the Claw (2)' compare equal."""
    roman = {"i": "1", "ii": "2", "iii": "3", "iv": "4", "v": "5"}
    t = re.sub(r"\b(?:part|pt)[ ._-]*(i{1,3}|iv|v)\b", lambda m: roman[m.group(1).lower()], t, flags=re.I)
    t = re.sub(r"\((\d)\)\s*$", r"\1", t)
    t = re.sub(r"\b(?:part|pt)[ ._-]*(\d)\b", r"\1", t, flags=re.I)
    return norm(re.sub(r"\b(?:one|i)\b$", "1", re.sub(r"\b(?:two|ii)\b$", "2", t, flags=re.I), flags=re.I))


def absolute_match(eps, stem, season_hint):
    """'008 The Forgotten', 'Episode 134 Title', '066-Two', 'Show - 01 GROUP': an absolute episode number,
    counted through the regular (non-special) episodes in order. A title in the filename must agree with that
    episode's title; a lone tag like 'L@mBerT' (release group) is ignored."""
    if season_hint is not None:
        return None
    m = re.match(r"^(?:episode|ep)?[ ._-]*(\d{1,3})(?:[ ._-]+(.*))?$", stem.strip(), re.I)
    if not m:
        return None
    n, title = int(m.group(1)), (m.group(2) or "").strip()
    regular = sorted((e for e in eps if e["season"] and e["season"] > 0), key=lambda e: (e["season"], e["number"]))
    if not 1 <= n <= len(regular):
        return None
    e = regular[n - 1]
    group_tag = bool(re.fullmatch(r"\S+", title)) and (re.search(r"[^A-Za-z0-9'!?,.-]", title) or
                                                     re.search(r"[a-z][A-Z]", title))
    if title and not group_tag:
        a, b = _title_key(title), _title_key(e["name"])
        if not a or (a != b and difflib.SequenceMatcher(None, a, b).ratio() < 0.75):
            return None
    return e["season"], [e["number"]], None, e["name"]


# ---------------------------------------------------------------- quality
CD_PART = re.compile(r"(?:^|[ ._\-\[(])(?:cd|disc|disk|dvd|pt)[ ._-]?([1-9])(?=$|[ ._\-\])])", re.I)


def cd_part(path):
    m = CD_PART.search(path.stem)
    return int(m.group(1)) if m else None


def file_title(path):
    """Title as the filename itself states it (folder only as fallback) - independent of Plex."""
    g = G(path.name)
    t = g.get("title") or ""
    if len(norm(t)) < 3:
        t = G(path.parent.name + path.suffix).get("title") or ""
    return t


def quality(info):
    """Sort key, higher is better: real source > resolution tier > modern codec > bitrate.
    Uses the file's actual stream info (mediainfo), never Plex's cached values or the filename."""
    name = info["path"].name + " " + str(info["path"].parent.name)
    low = 0 if LOW_SOURCE.search(name.replace(".", " ")) else 1
    dur, w, h, codec, br = probe(info["path"])
    px = (w or 0) * (h or 0)
    tier = 5 if px >= 3_000_000 else 4 if px >= 1_500_000 else 3 if px >= 700_000 else 2 if px >= 300_000 else 1 if px else 0
    modern = 1 if codec in ("hevc", "av1", "h264") else 0
    return (low, tier, modern, br or 0, info.get("size") or 0)


_mi_cache = {}


def probe(path):
    """Duration (ms) and width via mediainfo; only used for files Plex hasn't analysed."""
    if path in _mi_cache:
        return _mi_cache[path]
    from pymediainfo import MediaInfo
    dur = width = height = codec = br = None
    try:
        mi = MediaInfo.parse(str(path))
        for t in mi.tracks:
            if t.track_type == "General":
                dur = int(float(t.duration)) if t.duration else None
                br = int(t.overall_bit_rate) if t.overall_bit_rate else None
            if t.track_type == "Video" and width is None:
                width, height = t.width, t.height
                codec = {"avc": "h264", "hevc": "hevc", "av1": "av1"}.get((t.format or "").lower(), (t.format or "").lower())
    except Exception:
        pass
    _mi_cache[path] = (dur, width, height, codec, br)
    return _mi_cache[path]


VERSION_TAG = re.compile(r"\b(unedited|uncut|uncensored|unrated|extended|director'?s|theatrical|nick|broadcast|"
                         r"original|remastered|redux|alternate|version|cut|edition)\b", re.I)


def sub_lang_code(word):
    """'english'/'eng'/'en'/'sv'/'swe'/'chi' -> ISO 639-1. 'hi' (hearing impaired), 'cc', 'sdh' are flags, not languages."""
    if word in LANGS:
        return LANGS[word]
    if word in ("hi", "cc", "sdh", "forced", "full", "sub", "subs", "srt", "dvd", "web", "the", "and"):
        return None
    try:
        from babelfish import Language
        if len(word) == 2:
            return Language.fromietf(word).alpha2
        if len(word) == 3:
            return Language.fromalpha3b(word).alpha2
    except Exception:
        return None
    return None


def version_tag(path):
    """Words that mark a specific cut/version ('Nick Version', 'Unedited Pilot', 'Director's Cut')."""
    return " ".join(sorted({w.lower() for w in VERSION_TAG.findall(path.stem.replace(".", " "))}))


def title_agrees(a, b):
    """Both files' own names must point at the group's movie."""
    for it in (a, b):
        ft = file_title(it["path"])
        nt, ng = norm(ft), norm(it["title"])
        if not (sim(ft, it["title"]) >= 0.6 or (nt and ng and (nt in ng or ng in nt))):
            return False
    return True


# ---------------------------------------------------------------- planning
class Plan:
    def __init__(self):
        self.rows = []          # (action, src, dst, note)
        self.dupes = []         # (key, keeper, [losers])
        self.review = []        # (src, why)

    def add(self, action, src, dst="", note=""):
        self.rows.append((action, str(src), str(dst), note))


QBIT_UNREACHABLE = []      # set when qBittorrent couldn't be asked (reported in report.md)


def qbit_busy():
    """Paths qBittorrent still holds (downloading or seeding). Renaming them would break the torrent."""
    import urllib.request
    try:
        with urllib.request.urlopen(os.environ.get("QB_API", "http://127.0.0.1:8080/api/v2") + "/torrents/info", timeout=3) as r:
            return [os.path.normpath(t["content_path"]) for t in json.load(r)]
    except Exception as e:
        msg = f"couldn't reach qBittorrent ({e.__class__.__name__}): active downloads were NOT excluded from this plan"
        print("WARNING: " + msg, file=sys.stderr)
        QBIT_UNREACHABLE[:] = [msg]
        return []


def walk():
    """Yield files, skipping into opaque bundles (iTunes extras, DVD/BD folders) and live torrents."""
    busy = qbit_busy()
    if busy:
        print(f"skipping {len(busy)} item(s) qBittorrent is still downloading/seeding", file=sys.stderr)
    for lib in (MOVIES, TV):
        for dirpath, dirnames, filenames in os.walk(lib):
            if any(dirpath == b or dirpath.startswith(b + os.sep) for b in busy):
                dirnames[:] = []
                continue
            filenames = [f for f in filenames if os.path.join(dirpath, f) not in busy]
            dirnames[:] = [d for d in dirnames if not OPAQUE_DIR.search(d)]
            for f in filenames:
                yield lib, Path(dirpath) / f
            for d in os.listdir(dirpath):
                if OPAQUE_DIR.search(d):
                    yield lib, Path(dirpath) / d      # yielded as a unit, left alone


def build_plan():
    ov = load_overrides()
    skip_top = set(ov.get("leave_alone", []))
    SEASON1_SHOWS.update(ov.get("season1_numbering", []))
    strip_prefix_in = set(ov.get("strip_prefix_in", []))
    show_names = ov.get("show_names", {})           # top-level TV folder -> "Show (Year)"
    movie_names = ov.get("movie_names", {})         # rel path -> "Title (Year)"
    plex = plex_snapshot()
    plan = Plan()

    videos, subs, other = [], [], []
    for lib, p in walk():
        top = p.relative_to(lib).parts[0]
        if top in skip_top:
            if p.suffix.lower() in JUNK or p.name.lower() in JUNK_NAMES:
                plan.add("delete_junk", p, note="clutter (in leave-alone folder)")
            continue
        if p.is_dir():
            other.append(p)
            continue
        ext = p.suffix.lower()
        if p.name.lower() in JUNK_NAMES or ext in JUNK or p.name.startswith("._") or \
                re.match(r"~uTorrentPartFile_", p.name) or ext in (".!ut", ".part", ".crdownload"):
            plan.add("delete_junk", p, note="clutter")
        elif ext in VIDEO:
            if re.search(r"(^|[ ._-])sample([ ._-]|$)", p.stem, re.I) and p.stat().st_size < 600 * 2**20:
                plan.add("delete_junk", p, note="sample clip")
                continue
            videos.append((lib, p))
        elif ext in SUBS:
            subs.append(p)
        else:
            other.append(p)

    # ---- canonical TV shows: one per top-level folder, via Plex's matches
    folder_show = {}
    plex_shows = {}                                  # norm(title) -> (title, year, guid)
    votes = collections.defaultdict(collections.Counter)
    for f, recs in plex.items():
        for r in recs:
            if r["type"] == 4 and real_guid(r["show_guid"]):
                plex_shows[norm(r["show"])] = (r["show"], r["show_year"], r["show_guid"])
                if f.startswith(str(TV) + "/"):
                    top = Path(f).relative_to(TV).parts[0]
                    votes[top][(r["show"], r["show_year"])] += 1
    tv_tops = sorted({p.relative_to(TV).parts[0] for lib, p in videos if lib == TV})
    for top in tv_tops:
        if top in show_names:
            folder_show[top] = show_names[top]
        elif votes[top]:
            (t, y), _ = votes[top].most_common(1)[0]
            folder_show[top] = titled(t, y)
        elif (m := re.fullmatch(r"(.+?) \((\d{4})\)", top)):
            # already "Title (Year)" and Plex has no opinion: keep it (guessit cuts
            # "Star Trek - The Next Generation (1987)" down to "Star Trek")
            hit = plex_shows.get(norm(m.group(1)))
            folder_show[top] = titled(*hit[:2]) if hit and str(hit[1]) == m.group(2) else safe(top)
        else:
            g = G(top + ".mkv")
            t = g.get("title") or top
            hit = plex_shows.get(norm(t))
            folder_show[top] = titled(*hit[:2]) if hit else safe(t)

    def show_for_name(name):
        hit = plex_shows.get(norm(name))
        if hit:
            return titled(*hit[:2])
        for fs in folder_show.values():
            if norm(re.sub(r" \(\d{4}\)$", "", fs)) == norm(name):
                return fs
        return safe(name)

    # ---- classify each video
    items = []          # dicts: path, kind(movie/episode/extra), key, dst, plex info...
    for lib, p in videos:
        recs = plex.get(str(p), [])
        r0 = recs[0] if recs else {}
        info = {"path": p, "size": p.stat().st_size, "width": r0.get("width"), "codec": r0.get("codec"),
                "duration": r0.get("duration")}
        relp = p.relative_to(lib)
        # the top-level folder name doesn't count: "Complete Series + Extras" box sets hold real episodes
        in_extras = any(EXTRAS_WORDS.search(d) or d.lower() in {x.lower() for x in PLEX_EXTRAS}
                        for d in relp.parts[1:-1]) or \
            re.search(r"\bS\d{1,2}X\d{1,3}\b", p.stem) or \
            EXTRAS_WORDS.search(p.stem.replace(".", " ").replace("_", " "))

        if rel(p) in movie_names:
            m = re.match(r"^(.*) \((\d{4})\)$", movie_names[rel(p)])
            items.append(dict(info, kind="movie", title=m.group(1), year=int(m.group(2)), guid=None, solid=True))
            continue
        if lib == TV:
            top = relp.parts[0]
            show = folder_show[top]
            ep = parse_episode(p, TV / top) if len(relp.parts) > 1 else None
            if ep is None and len(relp.parts) == 1:          # loose file at TV root
                g = G(p.name)
                if g.get("type") == "episode" and g.get("season") is not None and g.get("episode") is not None:
                    show = show_for_name(g["title"])
                    e = g["episode"] if isinstance(g["episode"], list) else [g["episode"]]
                    ep = (g["season"], e, None, g.get("episode_title") or "")
            plex_eps = [r for r in recs if r["type"] == 4 and real_guid(r["guid"])]
            if len(plex_eps) == 1:
                lt = loose_title(p, show, top)
                if lt and plex_eps[0]["title"] and not titles_match(lt, plex_eps[0]["title"]):
                    plex_eps = []          # Plex matched the wrong episode (ordering mix-up): don't trust it
            if plex_eps and not in_extras:
                s = plex_eps[0]["season"]
                eps = sorted({r["index"] for r in plex_eps})
                part = ep[2] if ep else None
                ftitle = clean_hint(ep[3]) if ep else ""
                title = ftitle or (plex_eps[0]["title"] if len(plex_eps) == 1 else "")
                items.append(dict(info, kind="episode", show=show, season=s, eps=eps, part=part, title=title,
                                  ftitle=ftitle, solid=True))
            elif ep and not in_extras:
                s, eps, part, hint = ep
                ftitle = clean_hint(hint)
                items.append(dict(info, kind="episode", show=show, season=s, eps=eps, part=part,
                                  title=ftitle, ftitle=ftitle, solid=True))
            elif in_extras:
                items.append(dict(info, kind="extra", owner=TV / show, sub=None))
            elif (tm := tvmaze_match(show, p, TV / top)):
                s, eps, part, title = tm
                items.append(dict(info, kind="episode", show=show, season=s, eps=eps, part=part, title=title,
                                  solid=False))
            else:
                # a movie that landed in TV: only when the filename itself names one with a year (the show
                # folder's year would turn 'Batman - The Animated Series (1992)/002 x.mkv' into 'Batman (1992)')
                g = G(p.name)
                own_show = norm(re.sub(r" \(\d{4}\)$", "", show))      # not 'Marco.Polo.Christmas.special...'
                if g.get("type") == "movie" and g.get("year") and re.search(rf"\b{g['year']}\b", p.name) and \
                        not norm(g.get("title") or "").startswith(own_show):
                    items.append(dict(info, kind="movie", title=g["title"], year=g["year"], guid=None, solid=False))
                else:
                    plan.review.append((p, "TV file: couldn't work out season/episode"))
        else:
            relkey = rel(p)
            pm = [r for r in recs if r["type"] == 1 and real_guid(r["guid"])]
            name_for_parse = p.name
            if relp.parts[0] in strip_prefix_in:      # "BP1 Black Panther (2018) 1080p Surround.mp4"
                name_for_parse = re.sub(r"^[A-Z]{1,3}\d{1,2}\s+", "", name_for_parse)
            g = G(name_for_parse)
            if not (g.get("title") and g.get("year")):
                gp = G(str(relp))
                g = {**gp, **{k: v for k, v in g.items() if v}} if g.get("title") else gp
            # only an explicit S01E02 code makes a file in Movies an episode (guessit alone reads
            # "Blade Runner 2049" or "Star Wars Episode 4 1977" as episodes)
            if re.search(r"\bS\d{1,2}[ ._-]?E\d{1,3}\b", p.name, re.I) and g.get("type") == "episode" and \
                    g.get("season") is not None and g.get("episode") is not None:
                e = g["episode"] if isinstance(g["episode"], list) else [g["episode"]]
                items.append(dict(info, kind="episode", show=show_for_name(g["title"]), season=g["season"],
                                  eps=e, part=None, title="", solid=True))
                continue
            if in_extras:
                items.append(dict(info, kind="extra", owner=None, sub=relp.parts[0]))
                continue
            canon = re.fullmatch(r"(.+) \((\d{4})\)", p.parent.name) if len(relp.parts) == 2 else None
            if canon and not pm and (p.stem == p.parent.name or re.fullmatch(
                    re.escape(p.parent.name) + r"(?: - (?:pt|cd|part)\d| \{edition-[^}]+\})", p.stem, re.I)):
                # already 'Title (Year)/Title (Year).ext' (e.g. filed by the dashboard) and Plex has no say yet:
                # keep the name (guessit would cut 'Spider-Man - Brand New Day' to 'Spider-Man')
                items.append(dict(info, kind="movie", title=canon.group(1), year=int(canon.group(2)), guid=None,
                                  solid=True))
            elif relkey in movie_names:
                m = re.match(r"^(.*) \((\d{4})\)$", movie_names[relkey])
                items.append(dict(info, kind="movie", title=m.group(1), year=int(m.group(2)), guid=None, solid=True))
            elif pm:
                r = pm[0]
                # sanity: Plex's title should resemble what the filename/folder says
                fname_title = g.get("title") or p.stem
                ok = bool(r["year"]) and (sim(r["title"], fname_title) > 0.5 or
                                          norm(fname_title) in norm(r["title"]) or norm(r["title"]) in norm(str(relp)))
                if ok:
                    items.append(dict(info, kind="movie", title=r["title"], year=r["year"], guid=r["guid"],
                                      solid=True))
                else:
                    fy = g.get("year") or (int(m.group(1)) if (m := re.search(r"\((\d{4})\)", str(relp.parent))) else None)
                    if g.get("title") and fy:
                        items.append(dict(info, kind="movie", title=g["title"], year=fy, guid=None, solid=False))
                        plan.review.append((p, f"Plex thinks this is '{r['title']} ({r['year']})'; named it from "
                                               f"the filename as '{g['title']} ({fy})' instead"))
                    else:
                        plan.review.append((p, f"Plex thinks this is '{r['title']} ({r['year']})' but the filename "
                                               f"disagrees; left in place"))
            else:
                year = g.get("year")
                if not year:
                    # try the folder name for a year
                    m = re.search(r"\((\d{4})\)", str(relp.parent))
                    year = int(m.group(1)) if m else None
                if year and g.get("title"):
                    items.append(dict(info, kind="movie", title=g["title"], year=year, guid=None, solid=True))
                else:
                    plan.review.append((p, "movie: no year found, can't name it - add to overrides.json movie_names"))

    # ---- join unmatched movies to Plex movie identities by title+year
    by_ty = {}
    for it in items:
        if it["kind"] == "movie" and it["guid"]:
            by_ty[(norm(it["title"]), it["year"])] = it
    for it in items:
        if it["kind"] == "movie" and not it["guid"]:
            hit = by_ty.get((norm(it["title"]), it["year"]))
            if hit:
                it["title"], it["guid"] = hit["title"], hit["guid"]

    # ---- group and pick keepers
    groups = collections.defaultdict(list)
    for it in items:
        if it["kind"] == "movie":
            groups[("movie", it["guid"] or (norm(it["title"]), it["year"]), cd_part(it["path"]))].append(it)
        elif it["kind"] == "episode":
            groups[("ep", norm(it["show"]), it["season"], tuple(it["eps"]), it["part"])].append(it)
    # overlapping multi-episode files vs singles: never auto-delete those
    keepers = []
    for key, its in groups.items():
        if len(its) > 1:
            its.sort(key=quality, reverse=True)
        keep, rest = its[0], its[1:]
        keepers.append(keep)
        losers = []
        for it in rest:
            why = None
            if not (keep.get("solid") and it.get("solid")):
                why = "identity not certain"
            elif it["path"].parent == keep["path"].parent and key[0] == "ep":
                if keep.get("ftitle") and it.get("ftitle") and _title_key(keep["ftitle"]) != _title_key(it["ftitle"]):
                    continue          # two segments of one episode (SpongeBob '- pt1'/'- pt2'): both stay put, quietly
                why = "same folder as the other copy (might be a different segment)"
            elif version_tag(keep["path"]) != version_tag(it["path"]):
                why = f"different versions ('{version_tag(keep['path']) or 'plain'}' vs '{version_tag(it['path']) or 'plain'}')"
            elif key[0] == "movie" and not (title_agrees(it, keep)):
                why = "filenames name different movies"
            elif key[0] == "ep" and keep.get("ftitle") and it.get("ftitle") and \
                    sim(keep["ftitle"], it["ftitle"]) < 0.6 and \
                    not (norm(keep["ftitle"]) in norm(it["ftitle"]) or norm(it["ftitle"]) in norm(keep["ftitle"])):
                why = f"episode titles differ ('{keep['ftitle']}' vs '{it['ftitle']}') - different episode order?"
            else:
                d1 = probe(keep["path"])[0]
                d2 = probe(it["path"])[0]
                if not d1 or not d2:
                    why = "couldn't read running time"
                elif abs(d1 - d2) > max(0.05 * max(d1, d2), 4 * 60_000):
                    why = f"running times differ ({d1 // 60000} vs {d2 // 60000} min) - different cut?"
            if why:
                plan.review.append((it["path"], f"possible duplicate of {rel(keep['path'])}: {why}; kept both"))
                d1, d2 = probe(keep["path"])[0] or 0, probe(it["path"])[0] or 0
                if key[0] == "movie" and why.startswith("running times") and min(d1, d2) >= 0.8 * max(d1, d2):
                    it["edition"] = True          # genuinely a different cut: keep it, named as an edition
                    keepers.append(it)
                # otherwise: identity doubtful, leave the file exactly where it is
            else:
                losers.append(it)
                plan.add("delete_dupe", it["path"], note=f"worse copy of {rel(keep['path'])}")
        if losers:
            plan.dupes.append((key, keep, losers))

    # ---- destinations
    dsts = {}
    taken = set()

    def claim(dst):
        k = str(dst).lower()                  # exFAT is case-insensitive
        n = 2
        base = dst
        while k in taken:
            dst = base.with_name(f"{base.stem} ({n}){base.suffix}")
            k = str(dst).lower()
            n += 1
        taken.add(k)
        return dst

    for it in keepers:
        p, ext = it["path"], it["path"].suffix.lower()
        if it["kind"] == "movie":
            name = titled(it["title"], it["year"])
            fn = name
            if it.get("edition"):
                fn += " {edition-Alternate}"
            if cd_part(p):
                fn += f" - pt{cd_part(p)}"
            dst = MOVIES / name / (fn + ext)
        else:
            show = it["show"]
            sdir = f"Season {it['season']:02d}"          # specials: "Season 00"
            epcode = f"S{it['season']:02d}" + "-".join(f"E{e:02d}" for e in it["eps"])
            fn = f"{show} - {epcode}"
            if it.get("title") and not re.fullmatch(r"episode \d+", it["title"], re.I):
                fn += f" - {safe(it['title'])}"
            if it["part"]:
                fn += f" - pt{'ab'.index(it['part'].lower()) + 1}"
            dst = TV / show / sdir / (safe(fn)[:180] + ext)
        dsts[p] = claim(dst)

    # extras: attach to their show / movie when we can tell which
    main_by_top = collections.defaultdict(set)
    for it in keepers:
        if it["kind"] == "movie":
            top = it["path"].relative_to(MOVIES).parts[0] if it["path"].is_relative_to(MOVIES) else None
            if top:
                main_by_top[top].add(dsts[it["path"]].parent)
    for it in items:
        if it["kind"] != "extra":
            continue
        p = it["path"]
        owner = it["owner"]
        if owner is None:
            owners = main_by_top.get(it["sub"], set())
            if len(owners) == 1:
                owner = next(iter(owners))
        if owner is None:
            plan.review.append((p, "extra/bonus video: couldn't tell which movie it belongs to; left in place"))
            continue
        sub_parts = p.relative_to(MOVIES if p.is_relative_to(MOVIES) else TV).parts[1:-1]
        dsts[p] = claim(owner / plex_extra_folder(sub_parts, p.stem) / (safe(p.stem) + p.suffix.lower()))

    for it in keepers + [i for i in items if i["kind"] == "extra"]:
        p = it["path"]
        if p in dsts and dsts[p] != p:
            plan.add("move", p, dsts[p])

    # ---- subtitles follow their video
    deleted = {Path(r[1]) for r in plan.rows if r[0] == "delete_dupe"}
    vids_by_dir = collections.defaultdict(list)
    for lib, p in videos:
        vids_by_dir[p.parent].append(p)
    ep_of = {it["path"]: (it["season"], it["eps"][0]) for it in items if it["kind"] == "episode"}

    def sxe(t):
        m = re.search(r"S(\d{1,2})[ ._-]?E(\d{1,3})|(?<![0-9])(\d{1,2})x(\d{2,3})", t, re.I)
        if not m:
            return None
        g = m.groups()
        return int(g[0] or g[2]), int(g[1] or g[3])
    # one subtitle per video + language: the one already beside its video wins, then the biggest
    subs = sorted(subs, key=lambda x: (bool(re.search(r"sub", "/".join(x.parts[-3:-1]), re.I)), -x.stat().st_size
                                       if x.exists() else 0, str(x)))
    sub_slot = {}
    for s in subs:
        cand = [v for v in vids_by_dir.get(s.parent, []) if s.stem.lower().startswith(v.stem.lower())]
        if not cand and s.parent.name.lower() in ("subs", "subtitles", "sub"):
            sib = vids_by_dir.get(s.parent.parent, [])
            if len(sib) == 1:
                cand = sib
        if not cand and s.parent.parent.name.lower() in ("subs", "subtitles"):
            # Subs/<episode stem>/2_English.srt
            cand = [v for v in vids_by_dir.get(s.parent.parent.parent, []) if v.stem == s.parent.name]
        if not cand and len(vids_by_dir.get(s.parent, [])) == 1:
            cand = vids_by_dir[s.parent]
        if not cand and re.search(r"sub", s.parent.name, re.I):
            # a "Subs-EN" / "Eng subs" / "<Movie> Subs" folder: look beside it
            near = vids_by_dir.get(s.parent.parent, [])
            se = sxe(s.stem)
            if se:
                cand = [v for v in near if ep_of.get(v) == se]
            elif len({cd_part(v) for v in near}) == len(near) and near:
                pt = cd_part(s)
                cand = [v for v in near if cd_part(v) == pt] if pt else (near if len(near) == 1 else [])
        if not cand and s.is_relative_to(TV):
            # left behind when the videos moved to 'Show (Year)': find the episode anywhere in the show
            top = s.relative_to(TV).parts[0]
            show = folder_show.get(top) or top          # a folder holding only subtitles isn't mapped
            se = sxe(s.stem)
            if not se:
                dirs = s.relative_to(TV).parts[1:-1]
                sn = season_from_dirs(dirs)
                m = re.fullmatch(r"(?:episode|ep|e)[ ._-]*(\d{1,3})", s.parent.name, re.I)
                se = (sn, int(m.group(1))) if sn is not None and m else None
            if show and se:
                bare = lambda x: norm(re.sub(r" \(\d{4}\)$", "", x))     # 'Game of Thrones' ~ '... (2011)'
                cand = [it["path"] for it in keepers if it["kind"] == "episode" and bare(it["show"]) == bare(show)
                        and (it["season"], it["eps"][0]) == se]
                if len(cand) != 1:
                    cand = []
        if not cand:
            plan.review.append((s, "subtitle: couldn't tell which video it belongs to; left in place"))
            continue
        v = max(cand, key=lambda c: len(c.stem))
        if v in deleted:
            plan.add("delete_junk", s, note="subtitle of a deleted duplicate")
            continue
        if v not in dsts:
            continue
        tail = s.stem[len(v.stem):] if s.stem.lower().startswith(v.stem.lower()) else s.stem
        words = [w.lower() for w in re.split(r"[ ._\-\[\]()]+", tail) if w]
        # named languages ('english', 'eng') anywhere; bare ISO codes only at the end ('.sv', '-JPN'), where tags go
        lang = next((LANGS[w] for w in words if w in LANGS), None) or \
            next((x for x in map(sub_lang_code, [w for w in words if w not in ("forced", "sdh", "hi", "cc")][-1:]) if x), None)
        if not lang:          # 'Subs-EN', 'Subtitles/English/...' (never a movie folder: 'IT (2017)' isn't Italian)
            for d in (s.parent.name, s.parent.parent.name):
                fw = [w.lower() for w in re.split(r"[ ._\-\[\]()]+", d) if w]
                if re.search(r"sub", d, re.I):
                    lang = next((LANGS[w] for w in fw if w in LANGS), None)
                elif len(fw) == 1 and len(fw[0]) > 3 and fw[0] in LANGS:
                    lang = LANGS[fw[0]]
                if lang:
                    break
        flags = [w for w in ("forced", "sdh") if w in words] or (["sdh"] if "hi" in words else [])
        newstem = dsts[v].stem + "".join(f".{x}" for x in ([lang] if lang else []) + flags)
        slot = (str(dsts[v]).lower(), newstem.lower(), s.suffix.lower())
        in_place = s.parent == v.parent and v == dsts[v]
        if slot in sub_slot:
            if in_place:
                taken.add(str(s).lower())       # already beside its video: never deleted or renumbered
                continue
            plan.add("delete_junk", s, note=f"another {lang or 'untagged'} subtitle is already used for this video "
                                            f"({sub_slot[slot].name})")
            continue
        sub_slot[slot] = s
        dst = claim(dsts[v].with_name(newstem + s.suffix.lower()))
        if dst != s:
            plan.add("move", s, dst)

    for p in other:
        plan.review.append((p, "not a video/subtitle/clutter (left in place)"))
    return plan, items, folder_show


# ---------------------------------------------------------------- output
def human(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} PB"


def write_plan(plan, items, folder_show):
    OUT.mkdir(exist_ok=True)
    with open(OUT / "plan.tsv", "w") as f:
        f.write("action\tsrc\tdst\tnote\n")
        for r in plan.rows:
            f.write("\t".join(r) + "\n")
    size = lambda rows: sum(Path(r[1]).stat().st_size for r in rows if Path(r[1]).exists())
    acts = collections.defaultdict(list)
    for r in plan.rows:
        acts[r[0]].append(r)
    L = ["# Media cleanup plan (dry run)", ""]
    L.append(f"- Moves/renames: **{len(acts['move'])}**")
    L.append(f"- Duplicate videos to delete: **{len(acts['delete_dupe'])}** ({human(size(acts['delete_dupe']))})")
    L.append(f"- Clutter files to delete: **{len(acts['delete_junk'])}** ({human(size(acts['delete_junk']))})")
    L.append(f"- Left in place for you to look at: **{len(plan.review)}**")
    for w in QBIT_UNREACHABLE:
        L.append(f"- **Warning:** {w}")
    L += ["", "## TV folders -> show", ""]
    merged = collections.defaultdict(list)
    for top, show in sorted(folder_show.items()):
        merged[show].append(top)
    for show, tops in sorted(merged.items()):
        L.append(f"- **{show}** <- " + " | ".join(f"`{t}`" for t in tops))
    L += ["", "## Duplicates (keeper first, then deleted copies)", ""]
    def spec(it):
        d, w, h, c, br = probe(it["path"])
        return f"{w}x{h} {c} {(br or 0) // 1000}kbps {(d or 0) // 60000}min {human(it['size'])}"
    for key, keep, losers in sorted(plan.dupes, key=lambda d: str(d[0])):
        L.append(f"- KEEP `{rel(keep['path'])}` ({spec(keep)})")
        for l in losers:
            L.append(f"  - delete `{rel(l['path'])}` ({spec(l)})")
    L += ["", "## Needs a decision (nothing done to these)", ""]
    for p, why in sorted(plan.review, key=lambda x: str(x[0])):
        L.append(f"- `{rel(p)}` - {why}")
    (OUT / "report.md").write_text("\n".join(L) + "\n")


# ---------------------------------------------------------------- apply / undo
def apply():
    rows = [l.rstrip("\n").split("\t") for l in open(OUT / "plan.tsv")][1:]
    journal = open(OUT / "journal.jsonl", "a")
    import time
    journal.write(json.dumps({"action": "apply_start", "src": "", "dst": "", "ts": time.time()}) + "\n")
    done = errors = 0
    touched_dirs = set()
    for action, src, dst, note in rows:
        s = Path(src)
        try:
            if not s.exists():
                raise FileNotFoundError(src)
            if action == "move":
                d = Path(dst)
                d.parent.mkdir(parents=True, exist_ok=True)
                if d.exists() and not os.path.samefile(s, d):
                    raise FileExistsError(dst)
                if str(s).lower() == str(d).lower():          # case-only rename on exFAT
                    tmp = s.with_name(s.name + ".renaming")
                    os.rename(s, tmp)
                    os.rename(tmp, d)
                else:
                    os.rename(s, d)                         # same filesystem: instant
            elif action in ("delete_dupe", "delete_junk"):
                s.unlink()
            touched_dirs.add(s.parent)
            journal.write(json.dumps({"action": action, "src": src, "dst": dst}) + "\n")
            done += 1
        except Exception as e:
            errors += 1
            print(f"ERROR {action} {src}: {e}", file=sys.stderr)
    journal.close()
    # prune directories left empty
    pruned = 0
    for d in sorted(touched_dirs, key=lambda p: len(p.parts), reverse=True):
        while d not in (MOVIES, TV, ROOT) and d.is_relative_to(ROOT):
            try:
                d.rmdir()
                pruned += 1
            except OSError:
                break
            d = d.parent
    print(f"done: {done}  errors: {errors}  empty folders removed: {pruned}")


def undo(last=False):
    """Reverse the journaled moves, newest first. --last only reverses the most recent apply run.
    Case-only renames (exFAT is case-insensitive) are reversed too. Deleted files can't be restored."""
    import time
    lines = [json.loads(l) for l in open(OUT / "journal.jsonl") if l.strip()]
    start = 0
    if last:
        marks = [i for i, j in enumerate(lines) if j["action"] == "apply_start"]
        start = marks[-1] if marks else 0
    keep, todo = lines[:start], lines[start:]
    n = 0
    for j in reversed(todo):
        if j["action"] != "move":
            continue
        src, dst = Path(j["src"]), Path(j["dst"])
        case_only = j["src"].lower() == j["dst"].lower() and j["src"] != j["dst"]
        if not dst.exists():
            continue
        if case_only:
            tmp = dst.with_name(dst.name + ".renaming")
            os.rename(dst, tmp)
            os.rename(tmp, src)
            n += 1
        elif not src.exists():
            src.parent.mkdir(parents=True, exist_ok=True)
            os.rename(dst, src)
            n += 1
    print(f"moved back: {n} (deleted files cannot be restored)")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    with open(OUT / f"journal.undone-{stamp}.jsonl", "w") as f:       # never overwrite an earlier undo
        f.writelines(json.dumps(j) + "\n" for j in todo)
    if keep:
        with open(OUT / "journal.jsonl.tmp", "w") as f:
            f.writelines(json.dumps(j) + "\n" for j in keep)
        os.replace(OUT / "journal.jsonl.tmp", OUT / "journal.jsonl")
    else:
        (OUT / "journal.jsonl").unlink()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "plan"
    if cmd == "plan" and "--force" not in sys.argv:
        # Plex's DB is the main source of identity; after an apply it describes paths that no
        # longer exist until Plex rescans, and planning from it produces garbage names.
        plex = plex_snapshot()
        on_disk = sum(1 for f in plex if os.path.exists(f))
        if plex and on_disk < 0.9 * len(plex):
            sys.exit(f"Plex only knows {on_disk}/{len(plex)} of its files at their current paths - "
                     "rescan the libraries in Plex first (or pass --force).")
    if cmd == "plan":
        plan, items, fs = build_plan()
        write_plan(plan, items, fs)
        print(open(OUT / "report.md").read().split("## TV folders")[0])
    elif cmd == "apply":
        apply()
    elif cmd == "undo":
        undo(last="--last" in sys.argv)
    else:
        sys.exit(__doc__)
