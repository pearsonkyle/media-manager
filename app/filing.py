"""Plan, apply and undo the filing of ONE finished download.

Pure filesystem logic: every root and every lookup is passed in, so tests run on temp-dir fixtures.
Reuses the organizer's helpers (naming, junk/sub/extras rules); plans use its row format
(action, src, dst, note) and journals use its journal format ({"action", "src", "dst"}).

Rules (PROMPT-dashboard.md, sections 2 and 3.6):
  Movies/Title (Year)/Title (Year).ext, " - ptN" parts, subtitles "<video stem>.<lang>.srt",
  extras in Plex's own folder names; TV Shows/Show (Year)/Season NN/Show (Year) - SNNENN[-ENN] - Title.ext,
  specials in "Season 00", year seasons as "Season 1930"/S1930E02.
  Only the item's own paths are touched. Deletes are junk inside the download only. Renames only (same filesystem).
"""
import json, os, re, shutil, subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import config  # noqa: F401  (puts the organizer on sys.path)
import organize as O
from . import sniff
from .naming import PLEX_EXTRAS_LC, in_extras_dir, parse_ep, split_title_year

ARCHIVE = re.compile(r"\.(rar|r\d\d|zip|7z|\d{3})$", re.I)
SAMPLE = re.compile(r"(^|[ ._\-\[(])sample([ ._\-\])]|$)", re.I)
# release-group ad clips are named after the site ("RARBG.com.mp4", "www.YTS.MX.mp4"), never "Movie...-YTS"
AD_CLIP = re.compile(r"^(?:www\.)?(?:rarbg|yts|yify|etrg|torrentgalaxy)(?:[._ \-]|$)|^www\.", re.I)
INCOMPLETE_EXT = {".!qb", ".part", ".crdownload", ".!ut"}
EXTRA_MAP = [  # first match wins; Plex's exact extras folder names
    (r"behind[ ._-]?the[ ._-]?scenes|making[ ._-]?of", "Behind The Scenes"),
    (r"deleted[ ._-]?scenes?", "Deleted Scenes"),
    (r"featurettes?", "Featurettes"),
    (r"interviews?", "Interviews"),
    (r"trailers?|teasers?", "Trailers"),
    (r"\bshorts?\b", "Shorts"),
    (r"\bscenes?\b", "Scenes"),
]
SUB_DIRS = re.compile(r"^(subs?|subtitles?)$", re.I)
MiB = 2 ** 20


@dataclass
class Plan:
    rows: list = field(default_factory=list)        # dict(action, src, dst, note)
    blockers: list = field(default_factory=list)    # why this can't be applied automatically
    info: dict = field(default_factory=dict)        # main destination, duplicates, episode list...

    def add(self, action, src, dst="", note="", of=None):
        r = dict(action=action, src=str(src), dst=str(dst), note=note)
        if of is not None:
            r["of"] = str(of)          # subtitles: the video they belong to
        self.rows.append(r)

    def block(self, why):
        if why not in self.blockers:
            self.blockers.append(why)

    def to_json(self):
        return dict(rows=self.rows, blockers=self.blockers, info=self.info)


# ---------------------------------------------------------------- helpers
def ci_child(parent: Path, name: str) -> Path:
    """parent/name, reusing an existing entry that differs only in case (exFAT is case-insensitive)."""
    try:
        for n in os.listdir(parent):
            if n.lower() == name.lower():
                return parent / n
    except FileNotFoundError:
        pass
    return parent / name


def exists_ci(p: Path):
    q = ci_child(p.parent, p.name)
    return q if q.exists() else None


def find_existing_dir(parent: Path, title, year, year_tol=0):
    """An existing 'Title (Year)' folder, matched case-insensitively and ignoring punctuation."""
    try:
        names = sorted(os.listdir(parent))
    except FileNotFoundError:
        return None
    want = O.norm(title)
    for n in names:
        if not (parent / n).is_dir():
            continue
        t, y = split_title_year(n)
        if O.norm(t) != want:
            continue
        if year is None and y is None:
            return parent / n
        if year is not None and y is not None and abs(y - year) <= year_tol:
            return parent / n
        if year_tol and (year is None or y is None):      # TV: a folder without a year still counts
            return parent / n
    return None


def files_of(root: Path):
    if root.is_file():
        return [root]
    return sorted(p for p in root.rglob("*") if p.is_file() or (p.is_symlink()))


def under(p: Path, root: Path):
    p, root = Path(os.path.abspath(p)), Path(os.path.abspath(root))
    return p == root or root in p.parents


VIDEO_EXT = {".mkv", ".mp4", ".avi", ".m4v", ".mpg", ".mpeg", ".mov", ".wmv", ".ts", ".m2ts", ".webm", ".flv",
             ".divx", ".ogm", ".vob"}
SUB_EXT = {".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".sup", ".smi"}


def media_ext(name):
    """The extension if this is a video or subtitle file name, else None. Only the last extension counts
    ("Movie.mp4.exe" is an .exe)."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1].lower().removesuffix(".!qb")
    ext = "." + base.rsplit(".", 1)[-1] if "." in base else ""
    return ext if ext in VIDEO_EXT or ext in SUB_EXT else None


def wanted_files(files):
    """Which files of a torrent to download: [(index, name, size)] -> (keep, skip) index lists.
    An allowlist: videos (not samples or ad clips) and subtitles. Everything else is skipped: programs, scripts,
    archives, disc images, text, images. keep is empty when the torrent has no usable video."""
    keep, skip = [], []
    videos = []
    for i, name, size in files:
        ext = media_ext(name)
        if ext in VIDEO_EXT:
            *parts, base = name.replace("\\", "/").split("/")
            is_sample = (SAMPLE.search(base.rsplit(".", 1)[0]) or any(SAMPLE.search(d) for d in parts)) and size < 600 * MiB
            is_ad = AD_CLIP.search(base) and size < 50 * MiB
            (skip if is_sample or is_ad else videos).append(i)
        else:
            (keep if ext else skip).append(i)
    if not videos:
        return [], sorted(i for i, _n, _s in files)
    return sorted(keep + videos), sorted(skip)


def classify(root: Path):
    base = root.parent if root.is_file() else root
    out = dict(videos=[], subs=[], junk=[], archives=[], other=[], extras=[], incomplete=[], fake=[], base=base)
    for p in files_of(root):
        if p.is_symlink():
            out["other"].append(p)
            continue
        dirs = p.relative_to(base).parts[:-1]
        ext, name = p.suffix.lower(), p.name.lower()
        size = p.stat().st_size
        if ext in INCOMPLETE_EXT:
            out["incomplete"].append(p)
        elif name in O.JUNK_NAMES or ext in O.JUNK or p.name.startswith("._"):
            out["junk"].append((p, "clutter"))
        elif ARCHIVE.search(name):
            out["archives"].append(p)
        elif ext in O.VIDEO:
            why = sniff.problem(p, subtitle=False)
            if (SAMPLE.search(p.stem) or any(d.lower() in ("sample", "samples") for d in dirs)) and size < 600 * MiB:
                out["junk"].append((p, "sample clip"))
            elif AD_CLIP.search(p.stem) and size < 50 * MiB:
                out["junk"].append((p, "release-group ad clip"))
            elif why:
                out["fake"].append((p, why))
            elif in_extras_dir(dirs):
                out["extras"].append(p)
            else:
                out["videos"].append(p)
        elif ext in O.SUBS:
            why = sniff.problem(p, subtitle=True)
            if why:
                out["fake"].append((p, why))
            else:
                out["subs"].append(p)
        else:
            out["other"].append(p)
    return out


def extra_folder(p: Path, base: Path):
    text = " ".join(list(p.relative_to(base).parts[:-1]) + [p.stem]).replace(".", " ").replace("_", " ")
    for part in p.relative_to(base).parts[:-1]:          # already a Plex extras folder name
        if part.lower() in PLEX_EXTRAS_LC and part.lower() != "extras":
            return next(x for x in ("Behind The Scenes", "Deleted Scenes", "Featurettes", "Interviews", "Scenes",
                                    "Shorts", "Trailers", "Other") if x.lower() == part.lower())
    for rx, folder in EXTRA_MAP:
        if re.search(rx, text, re.I):
            return folder
    return "Other"


def sub_lang(words):
    for w in reversed(words):
        if len(w) > 3 and w in O.LANGS:
            return O.LANGS[w]
    for w in reversed(words):
        if len(w) == 3 and w in O.LANGS:
            return O.LANGS[w]
    if words and len(words[-1]) == 2 and words[-1] in O.LANGS:
        return O.LANGS[words[-1]]
    return None


def _words(s):
    return [w.lower() for w in re.split(r"[ ._\-\[\]()]+", s) if w]


SXE = re.compile(r"S(\d{1,4})[ ._-]?E(\d{1,3})|(?<![0-9])(\d{1,2})x(\d{2,3})", re.I)


def _sxe(t):
    m = SXE.search(t)
    if not m:
        return None
    g = m.groups()
    return int(g[0] or g[2]), int(g[1] or g[3])


class Claims:
    """Destination names already used in this plan, case-insensitively."""

    def __init__(self):
        self.taken = set()

    def claim(self, dst: Path, sub_dup=False):
        k = str(dst).lower()
        if k not in self.taken:
            self.taken.add(k)
            return dst, False
        n = 2
        while True:
            if sub_dup:      # Title.en.srt -> Title.2.en.srt (Plex reads the language from the last token)
                stem, _, lang = dst.stem.rpartition(".") if "." in dst.stem else (dst.stem, "", "")
                cand = dst.with_name(f"{stem}.{n}.{lang}{dst.suffix}" if stem else f"{dst.stem}.{n}{dst.suffix}")
            else:
                cand = dst.with_name(f"{dst.stem} ({n}){dst.suffix}")
            if str(cand).lower() not in self.taken:
                self.taken.add(str(cand).lower())
                return cand, True
            n += 1


def _common(plan: Plan, c: dict, root: Path, dsts: dict, claims: Claims, ep_of=None):
    """Subtitles, junk, archives, leftovers - shared by movies and TV. dsts: {video src: video dst}."""
    base = c["base"]
    vids = list(dsts)
    ep_of = ep_of or {}
    def order(p):   # "English.srt" before "2_English.srt" before "3_English.srt" (RARBG numbering)
        m = re.match(r"^(\d+)_", p.name)
        return (str(p.parent), int(m.group(1)) if m else 0, p.name)
    for s in sorted(c["subs"], key=order):
        cand = [v for v in vids if v.parent == s.parent and s.stem.lower().startswith(v.stem.lower())]
        if not cand:   # Subs/<video stem>/2_English.srt
            cand = [v for v in vids if v.stem.lower() == s.parent.name.lower()]
        if not cand:
            se = _sxe(s.stem) or _sxe(s.parent.name)
            if se:
                cand = [v for v in vids if ep_of.get(v) and ep_of[v][0] == se[0] and se[1] in ep_of[v][1]]
        if not cand:   # Subs/ beside a single video, or a lone video in the download
            mains = [v for v in vids if not in_extras_dir(v.relative_to(base).parts[:-1])]
            if len(mains) == 1:
                cand = mains
        if not cand:
            plan.block(f"subtitle {s.relative_to(base)}: can't tell which video it belongs to")
            continue
        v = max(cand, key=lambda x: len(x.stem))
        tail = s.stem[len(v.stem):] if s.stem.lower().startswith(v.stem.lower()) else s.stem
        words = _words(tail)
        lang = sub_lang(words)
        if not lang and (SUB_DIRS.match(s.parent.name) or re.search(r"sub", s.parent.name, re.I)):
            lang = sub_lang(_words(s.parent.name))
        flags = [w for w in ("forced", "sdh") if w in words]
        if "cc" in words and "sdh" not in flags:
            flags.append("sdh")
        vd = dsts[v]
        newstem = vd.stem + "".join(f".{x}" for x in ([lang] if lang else []) + flags)
        dst, _ = claims.claim(vd.with_name(newstem + s.suffix.lower()), sub_dup=True)
        if exists_ci(dst) and not _same(s, dst):
            plan.block(f"{dst.name} already exists")
        if dst != s:
            plan.add("move", s, dst, "subtitle", of=v)
    for p, why in c["junk"]:
        plan.add("delete_junk", p, note=why)
    if c["incomplete"]:
        plan.block("download still has incomplete parts: " + ", ".join(p.name for p in c["incomplete"][:3]))
    if c["archives"]:
        plan.block("archives (" + ", ".join(p.name for p in c["archives"][:3]) + ") are not extracted automatically yet")
    for p, why in c["fake"]:
        plan.block(f"{p.relative_to(base)} {why}: not filed, don't open it")
    if c["other"]:
        plan.block("files that aren't video, subtitles or junk were left in place: "
                   + ", ".join(str(p.relative_to(base)) for p in c["other"][:5]))


def _same(a: Path, b: Path):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


# ---------------------------------------------------------------- movies
def _extracted(c, extracted):
    if extracted:
        c["junk"] += [(a, "archive (extracted and verified)") for a in c["archives"]]
        c["archives"] = []
    return c


def plan_movie(root: Path, title: str, year, movies_root: Path, have=None, extracted=False) -> Plan:
    """have(title, year) -> list of existing library files (outside this download) for that movie."""
    plan = Plan()
    c = _extracted(classify(root), extracted)
    base = c["base"]
    if not title or not year:
        plan.block("movie title and year are needed")
        return plan
    name = O.titled(title, year)
    existing = find_existing_dir(movies_root, title, year)
    folder = existing if existing is not None else movies_root / name   # may be the download itself
    fname = folder.name
    plan.info.update(kind="movie", title=title, year=year, folder=str(folder))
    mains = list(c["videos"])
    if len(mains) > 1:                          # stray featurettes next to the movie
        keyworded = [v for v in mains if O.EXTRAS_WORDS.search(v.stem.replace(".", " ").replace("_", " "))]
        if keyworded and len(keyworded) < len(mains):
            c["extras"] += keyworded
            mains = [v for v in mains if v not in keyworded]
    if not mains:
        plan.block("no video file found" + (" (it's packed in archives)" if c["archives"] else ""))
    claims = Claims()
    dsts = {}
    if len(mains) > 1:
        parts = [O.cd_part(v) for v in mains]
        if None in parts or len(set(parts)) != len(parts):
            plan.block(f"{len(mains)} videos and no CD/part numbering: can't tell which one is the movie")
    for v in sorted(mains):
        pt = O.cd_part(v) if len(mains) > 1 else None
        fn = fname + (f" - pt{pt}" if pt else "")
        dst, dup = claims.claim(folder / (fn + v.suffix.lower()))
        if dup:
            plan.block(f"two videos would both be named {dst.name}")
        hit = exists_ci(dst)
        if hit and not _same(v, hit):
            plan.block(f"{hit} already exists")
        dsts[v] = dst
    for v in sorted(c["extras"]):
        ef = extra_folder(v, base)
        dst, _ = claims.claim(folder / ef / (O.safe(v.stem) + v.suffix.lower()))
        if exists_ci(dst) and not _same(v, dst):
            plan.block(f"{dst} already exists")
        dsts[v] = dst
    # the library must not already have it
    if have:
        dup = [f for f in have(title, year) if not under(Path(f["file"]), root)]
        if dup:
            plan.block(f"your library already has {name}: " + ", ".join(Path(f["file"]).name for f in dup[:3]))
            plan.info["duplicates"] = [dict(f, src=str(m)) for f in dup for m in sorted(mains)[:1]]
    if existing is not None and not under(existing, root):
        vids_there = [p for p in existing.iterdir() if p.is_file() and p.suffix.lower() in O.VIDEO]
        if vids_there and "duplicates" not in plan.info:
            plan.block(f"{existing.name}/ already holds a video ({vids_there[0].name})")
            plan.info["duplicates"] = [dict(file=str(p), src=str(m)) for p in vids_there for m in sorted(mains)[:1]]
    for v, d in dsts.items():
        if d != v:
            plan.add("move", v, d, "extra" if v in c["extras"] else "movie")
    _common(plan, c, root, dsts, claims)
    plan.info["main"] = str(dsts[sorted(mains)[0]]) if mains else None
    return plan


# ---------------------------------------------------------------- TV
def _ep_title(titles):
    titles = [t for t in titles if t]
    if not titles:
        return ""
    if len(titles) == 1:
        return titles[0]
    strip = [re.sub(r"\s*(\(\d\)|,?\s*part\s*\w+|pt\.?\s*\d)$", "", t, flags=re.I).strip() for t in titles]
    if len({O.norm(s) for s in strip}) == 1:
        return strip[0]
    return " & ".join(titles)


def plan_tv(root: Path, show_folder: Path, episodes: dict, have_episode=None, match_title=None,
            expect=None, extracted=False, force=None) -> Plan:
    """show_folder: TV Shows/Show (Year) (existing or new). episodes: {(season, number): title} from TVmaze.
    have_episode(s, e) -> list of existing files (outside this download). match_title(path, base) -> (s, [e]) | None.
    expect: optional (season, episode|None) the user asked for."""
    plan = Plan()
    c = _extracted(classify(root), extracted)
    base = c["base"]
    show = show_folder.name
    plan.info.update(kind="tv", show=show, folder=str(show_folder), episodes=[])
    if not c["videos"]:
        plan.block("no video file found" + (" (it's packed in archives)" if c["archives"] else ""))
    claims = Claims()
    dsts, ep_of = {}, {}
    for v in sorted(c["videos"]):
        r = parse_ep(v, base)
        how = "filename"
        if r is None and match_title:
            r = match_title(v, base)
            how = "episode title"
        if r is None and force and force[0] is not None and force[1] is not None and len(c["videos"]) == 1:
            r, how = (int(force[0]), [int(force[1])]), "you"
        if r is None:
            plan.block(f"{v.relative_to(base)}: can't tell which episode this is")
            continue
        s, eps = r
        unknown = [e for e in eps if (s, e) not in episodes]
        if unknown:
            plan.block(f"{v.name}: S{s:02d}" + "".join(f"E{e:02d}" for e in unknown) + " isn't on TVmaze")
        if expect and expect[0] is not None and s != expect[0]:
            plan.block(f"{v.name} is season {s}, but you asked for season {expect[0]}")
        if expect and expect[1] is not None and expect[1] not in eps:
            plan.block(f"{v.name} is S{s:02d}E{eps[0]:02d}, but you asked for episode {expect[1]}")
        ep_of[v] = (s, eps)
        code = f"S{s:02d}" + "-".join(f"E{e:02d}" for e in eps)
        title = _ep_title([episodes.get((s, e), "") for e in eps])
        fn = f"{show} - {code}" + (f" - {O.safe(title)}" if title else "")
        season_dir = ci_child(show_folder, f"Season {s:02d}") if show_folder.exists() else show_folder / f"Season {s:02d}"
        dst, dup = claims.claim(season_dir / (O.safe(fn)[:180] + v.suffix.lower()))
        if dup:
            plan.block(f"two files are both {code}")
        hit = exists_ci(dst)
        if hit and not _same(v, hit):
            plan.block(f"{hit} already exists")
        if have_episode:
            for e in eps:
                dup_files = [f for f in have_episode(s, e) if not under(Path(f["file"]), root)]
                if dup_files:
                    plan.block(f"your library already has S{s:02d}E{e:02d}: {Path(dup_files[0]['file']).name}")
                    plan.info.setdefault("duplicates", []).extend(dict(f, season=s, episode=e, src=str(v)) for f in dup_files)
        plan.info["episodes"].append(dict(src=str(v), season=s, episodes=eps, title=title, how=how))
        dsts[v] = dst
    for v in sorted(c["extras"]):
        ef = extra_folder(v, base)
        dst, _ = claims.claim(show_folder / ef / (O.safe(v.stem) + v.suffix.lower()))
        if exists_ci(dst) and not _same(v, dst):
            plan.block(f"{dst} already exists")
        dsts[v] = dst
    for v, d in dsts.items():
        if d != v:
            plan.add("move", v, d, "extra" if v in c["extras"] else "episode")
    _common(plan, c, root, dsts, claims, ep_of)
    main = [d for v, d in dsts.items() if v not in c["extras"]]
    plan.info["main"] = str(main[0]) if len(main) == 1 else str(show_folder) if main else None
    return plan


# ---------------------------------------------------------------- apply / undo
class ApplyError(Exception):
    pass


def check_rows(rows, root: Path, replace_ok=()):
    ok_outside = {os.path.abspath(p) for p in replace_ok}
    for r in rows:
        inside = under(Path(r["src"]), root)
        if r["action"] == "delete_dupe" and not inside and os.path.abspath(r["src"]) in ok_outside:
            continue
        if not inside:
            raise ApplyError(f"refusing: {r['src']} is outside the download")
        if r["action"] not in ("move", "delete_junk", "delete_dupe"):
            raise ApplyError(f"refusing: unknown action {r['action']}")


def _rename(s: Path, d: Path):
    if str(s).lower() == str(d).lower() and str(s) != str(d):     # case-only rename on exFAT
        tmp = s.with_name(s.name + ".renaming")
        os.rename(s, tmp)
        os.rename(tmp, d)
    else:
        os.rename(s, d)


def _dev(p: Path):
    while not p.exists():
        p = p.parent
    return os.stat(p).st_dev


def prune(start_dirs, stop_dirs):
    """Remove directories left empty, bottom-up, never a stop dir or anything above one."""
    stop = {Path(os.path.abspath(d)) for d in stop_dirs}
    n = 0
    for d in sorted({Path(os.path.abspath(x)) for x in start_dirs}, key=lambda p: len(p.parts), reverse=True):
        while d not in stop and any(s in d.parents for s in stop):
            try:
                d.rmdir()
                n += 1
            except OSError:
                break
            d = d.parent
    return n


def apply_rows(rows, root: Path, stop_dirs, journal: Path, on_action=None, replace_ok=()):
    """Moves first, then deletes. Library files being replaced (delete_dupe outside the download, only those
    listed in replace_ok after you confirmed) are first set aside, and restored if any move fails.
    A failing move rolls back the moves already made; nothing is deleted before all moves succeed.
    Every action is appended to `journal` (organizer format) and reported to on_action(row)."""
    check_rows(rows, root, replace_ok)
    moves = [r for r in rows if r["action"] == "move"]
    replaced = [r for r in rows if r["action"] == "delete_dupe" and not under(Path(r["src"]), root)]
    deletes = [r for r in rows if r["action"] in ("delete_junk", "delete_dupe") and r not in replaced]
    done, aside = [], []
    journal.parent.mkdir(parents=True, exist_ok=True)
    with open(journal, "a") as jf:
        def log(r, action=None):
            jf.write(json.dumps({"action": action or r["action"], "src": r["src"], "dst": r.get("dst") or ""}) + "\n")
            jf.flush()
            if on_action:
                on_action(dict(r, action=action or r["action"]))
        try:
            for r in replaced:
                s = Path(r["src"])
                if not s.exists():
                    raise ApplyError(f"{s} is gone")
                tmp = s.with_name(s.name + ".replaced-by-dashboard")
                os.rename(s, tmp)
                aside.append((s, tmp, r))
            for r in moves:
                s, d = Path(r["src"]), Path(r["dst"])
                if not s.exists():
                    raise ApplyError(f"{s} is gone")
                if _dev(s) != _dev(d.parent):
                    raise ApplyError(f"refusing to copy across filesystems: {s} -> {d}")
                hit = exists_ci(d)
                if hit and not _same(s, hit):
                    raise ApplyError(f"{d} already exists")
                d.parent.mkdir(parents=True, exist_ok=True)
                _rename(s, d)
                log(r)
                done.append(r)
        except Exception as e:
            for r in reversed(done):
                try:
                    _rename(Path(r["dst"]), Path(r["src"]))
                    log(r, "undo_move")
                except OSError:
                    pass
            for s, tmp, _r in aside:
                try:
                    os.rename(tmp, s)
                except OSError:
                    pass
            prune([Path(r["dst"]).parent for r in done], stop_dirs)
            raise ApplyError(f"{e}; rolled back {len(done)} move(s)") from e
        for s, tmp, r in aside:
            tmp.unlink()
            log(r)
            done.append(r)
        for r in deletes:
            s = Path(r["src"])
            if s.exists():
                s.unlink()
                log(r)
                done.append(r)
    touched = [Path(r["src"]).parent for r in done]
    if root.is_dir() or not root.exists():
        touched.append(root)
    prune(touched, stop_dirs)
    return done


def undo_moves(moves, stop_dirs):
    """Reverse moves (newest first). Case-only renames work on exFAT. Returns (moved_back, problems)."""
    back, problems = 0, []
    for r in reversed(moves):
        s, d = Path(r["src"]), Path(r["dst"])
        case_only = str(s).lower() == str(d).lower()
        if not d.exists():
            problems.append(f"{d} is gone")
            continue
        if s.exists() and not case_only:
            problems.append(f"{s} exists again; left {d} where it is")
            continue
        s.parent.mkdir(parents=True, exist_ok=True)
        _rename(d, s)
        back += 1
    prune([Path(r["dst"]).parent for r in moves], stop_dirs)
    return back, problems


def archive_sets(archives):
    """First volume of each archive set: x.rar / x.part01.rar / x.zip / x.7z / x.001 (not .r00, .part02.rar, .002)."""
    firsts = []
    for a in sorted(archives):
        n = a.name.lower()
        m = re.search(r"\.part0*(\d+)\.rar$", n)
        if m:
            if int(m.group(1)) == 1:
                firsts.append(a)
        elif n.endswith((".rar", ".zip", ".7z")):
            firsts.append(a)
        elif re.search(r"\.0*1$", n) and re.search(r"\.\d{3}$", n):
            firsts.append(a)
    return firsts


def _listing(tool, a):
    if os.path.basename(tool) == "unrar":
        r = subprocess.run([tool, "lb", str(a)], capture_output=True, text=True, timeout=600)
        return [l for l in r.stdout.splitlines() if l.strip()] if r.returncode == 0 else None
    r = subprocess.run([tool, "l", "-ba", "-slt", str(a)], capture_output=True, text=True, timeout=600)
    if r.returncode:
        return None
    out, path, folder = [], None, False
    for line in r.stdout.splitlines() + [""]:
        if line.startswith("Path = "):
            path = line[7:]
        elif line.startswith("Folder = "):
            folder = line.endswith("+")
        elif not line.strip() and path:
            if not folder:
                out.append(path)
            path, folder = None, False
    return out


def extract_archives(c, root: Path):
    """Extract archive sets in place (unrar for RAR, 7z for the rest). Verified = the archive tests OK, extraction
    succeeds, and every listed file exists afterwards. Returns (ok, message, archives)."""
    unrar, sevenz = shutil.which("unrar"), shutil.which("7z") or shutil.which("7za")
    sets = archive_sets(c["archives"])
    if not sets:
        return False, "couldn't find the first volume of the archive set", []
    for a in sets:
        is_rar = bool(re.search(r"\.rar$", a.name, re.I))
        tool = unrar if is_rar and unrar else sevenz
        if not tool:
            return False, "install unrar and 7z (sudo apt install unrar p7zip-full)", []
        dest = a.parent
        names = _listing(tool, a)
        if not names:
            return False, f"can't list {a.name}", []
        for n in names:
            if os.path.isabs(n) or ".." in Path(n).parts:
                return False, f"{a.name} contains an unsafe path: {n}", []
            if not media_ext(n):
                return False, f"{a.name} was not extracted: it contains {n}, which isn't video or subtitles", []
        if os.path.basename(tool) == "unrar":
            t = subprocess.run([tool, "t", "-idq", str(a)], capture_output=True, timeout=3600)
            x = None if t.returncode else subprocess.run([tool, "x", "-o-", "-idq", str(a), str(dest) + "/"],
                                                          capture_output=True, timeout=3600)
        else:
            t = subprocess.run([tool, "t", str(a)], capture_output=True, timeout=3600)
            x = None if t.returncode else subprocess.run([tool, "x", "-aos", f"-o{dest}", str(a)],
                                                          capture_output=True, timeout=3600)
        if t.returncode:
            return False, f"{a.name} failed its integrity test", []
        if x.returncode:
            return False, f"extracting {a.name} failed", []
        missing = [n for n in names if not (dest / n).exists()]
        if missing:
            return False, f"after extracting {a.name}, {len(missing)} file(s) are missing", []
    return True, f"extracted and verified {len(sets)} archive set(s)", list(c["archives"])
