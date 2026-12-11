"""Paths and config. config.toml is created with defaults on first run."""
import os, sys, tomllib
from pathlib import Path

HOME = Path.home()
REPO = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(os.environ.get("MEDIA_DASHBOARD_CONFIG_DIR", HOME / ".config" / "media-dashboard"))
CONFIG_FILE = CONFIG_DIR / "config.toml"
DATA = Path(os.environ.get("MEDIA_DASHBOARD_DATA", HOME / ".local" / "share" / "media-dashboard"))
CACHE = DATA / "cache"
ORGANIZER = REPO / "organizer"          # organize.py + llm.py ship with the dashboard

DEFAULT_TOML = (REPO / "config.example.toml").read_text()


def _merge(a, b):
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(a.get(k), dict):
            _merge(a[k], v)
        else:
            a[k] = v
    return a


def load():
    if not CONFIG_FILE.exists():
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(DEFAULT_TOML)
        CONFIG_FILE.chmod(0o600)
    cfg = tomllib.loads(DEFAULT_TOML)
    try:
        _merge(cfg, tomllib.loads(CONFIG_FILE.read_text()))
    except Exception as e:
        print(f"config.toml unreadable, using defaults: {e}", file=sys.stderr)
    key = os.environ.get("TMDB_API_KEY") or cfg["tmdb"]["api_key"]
    cfg["tmdb"]["api_key"] = key or ""
    return cfg


CFG = load()


def _path(v, default):
    return Path(os.path.expanduser(v)) if v else default


PLEX_DB_DIR = _path(CFG["plex"]["db_dir"], Path())
ORGANIZER_DATA = _path(CFG["organizer"]["data_dir"], DATA / "organizer")
_tl = [_path(CFG["torlink"]["dir"], None)] if CFG["torlink"]["dir"] else [REPO / "vendor" / "torlink", HOME / "Programs" / "torlink"]
TORLINK_DIR = next((d for d in _tl if (d / "dist" / "cli.cjs").exists()), _tl[0])
TORLINK = TORLINK_DIR / "dist" / "cli.cjs"

for d in (DATA, CACHE, ORGANIZER_DATA):
    d.mkdir(parents=True, exist_ok=True)

# organize.py reads its paths from the environment, both in-process (import) and as a subprocess
os.environ.update(MEDIA_ROOT=CFG["paths"]["media_root"], MEDIA_MOVIES=CFG["paths"]["movies"],
                  MEDIA_TV=CFG["paths"]["tv"], PLEX_DB_DIR=str(PLEX_DB_DIR), ORGANIZER_DATA=str(ORGANIZER_DATA))

if str(ORGANIZER) not in sys.path:
    sys.path.insert(0, str(ORGANIZER))
