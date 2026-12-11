"""Shared filename helpers (organizer-backed)."""
import re
from pathlib import Path
from . import config  # noqa: F401  (puts the organizer on sys.path)
import organize as O

# canonical: "Show (Year) - S01E02-E03 - Title.ext", also year seasons "S1930E02"
CANON = re.compile(r"(?:^|[ ._-])S(?P<s>\d{1,4})[ ._-]?E(?P<e>\d{1,4})(?P<more>(?:-?E\d{1,4})*)(?![0-9])", re.I)
YEAR_SEASON_DIR = re.compile(r"^season[ ._-]*(\d{4})$", re.I)
PLEX_EXTRAS = ["Behind The Scenes", "Deleted Scenes", "Featurettes", "Interviews", "Scenes", "Shorts",
               "Trailers", "Other"]
PLEX_EXTRAS_LC = {x.lower() for x in PLEX_EXTRAS} | {"extras"}


def parse_ep(path: Path, show_dir: Path):
    """(season, [episodes]) for a file inside a show folder, or None."""
    m = CANON.search(path.stem)
    if m:
        s, e = int(m.group("s")), int(m.group("e"))
        eps = [e] + [int(x) for x in re.findall(r"\d+", m.group("more") or "")]
        if len(eps) == 2 and eps[1] > eps[0] + 1:
            eps = list(range(eps[0], eps[1] + 1))
        return s, eps
    try:
        r = O.parse_episode(path, show_dir)
    except Exception:
        r = None
    if r:
        return r[0], list(r[1])
    # Season 1930 folder + "E02" style names
    for d in reversed(path.relative_to(show_dir).parts[:-1]):
        ym = YEAR_SEASON_DIR.match(d)
        if ym:
            em = re.search(r"(?:^|[ ._-])E(?:p(?:isode)?)?[ ._-]?(\d{1,3})(?![0-9])", path.stem, re.I)
            if em:
                return int(ym.group(1)), [int(em.group(1))]
    return None


def in_extras_dir(rel_parts):
    return any(p.lower() in PLEX_EXTRAS_LC or O.EXTRAS_WORDS.search(p) for p in rel_parts)


def split_title_year(name):
    m = re.match(r"^(.*?)\s*\((\d{4})\)\s*$", name)
    return (m.group(1), int(m.group(2))) if m else (name, None)
