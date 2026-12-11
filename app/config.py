"""Paths and config. config.toml is created with defaults on first run."""
import os, sys, tomllib
from pathlib import Path

HOME = Path.home()
CONFIG_DIR = HOME / ".config" / "media-dashboard"
CONFIG_FILE = CONFIG_DIR / "config.toml"
DATA = HOME / ".local" / "share" / "media-dashboard"
CACHE = DATA / "cache"
ORGANIZER = HOME / "Programs" / "misc" / "media-organizer"
TORLINK = HOME / "Programs" / "torlink" / "dist" / "cli.cjs"
PLEX_DB_DIR = Path("/var/lib/plexmediaserver/Library/Application Support/Plex Media Server/"
                   "Plug-in Support/Databases")

DEFAULT_TOML = """\
# media-dashboard config. Restart the dashboard after editing.
[server]
port = 8765
# Required when listening beyond localhost (./start.sh). Send as "Authorization: Bearer <token>"
# or open http://<host>:<port>/?token=<token> once (sets a cookie).
auth_token = ""
# Let devices on your home wifi/ethernet in without the token (docker, Tailscale and VPN addresses still need it).
trust_lan = false

[paths]
media_root = "/mnt/media"
movies = "/mnt/media/Movies"
tv = "/mnt/media/TV Shows"
incoming = "/mnt/media/Incoming"
incomplete = "/mnt/media/.incomplete"

[qbittorrent]
api = "http://127.0.0.1:8080/api/v2"

[torlink]
# node binary for torlink; empty = auto (PATH, then ~/.nvm)
node = ""

[tmdb]
# or set the TMDB_API_KEY environment variable
api_key = ""

[llm]
# OpenAI-compatible endpoints, tried in order. Model ids are read from each server's /v1/models
# unless you pin one with "url|model-id".
endpoints = ["http://192.168.1.77:1234/v1", "http://127.0.0.1:1234/v1"]

[pipeline]
# file finished downloads automatically when the identity is confirmed and nothing collides
auto_apply = true
stable_seconds = 10     # files must be unchanged this long before filing
# tell qBittorrent to skip everything but video + subtitle files (no .nfo, .txt, images, samples, ad clips)
skip_junk_files = true

[missing]
include_specials = false

[bestfit]
# weights for "best fit" torrent sorting (higher = more preferred)
res_1080p = 30
res_2160p = 10
res_720p = 15
res_other = 0
codec_x265 = 10
codec_x264 = 8
source_bluray = 10
source_web = 10
source_hdtv = 3
low_source = -100
no_seeders = -40        # dead torrents sink
seeders_log = 6         # x log10(seeders+1)
movie_ideal_gb = [2, 15]
episode_ideal_gb = [0.3, 3]
size_penalty = 15
"""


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
    cfg = tomllib.loads(DEFAULT_TOML)
    try:
        _merge(cfg, tomllib.loads(CONFIG_FILE.read_text()))
    except Exception as e:
        print(f"config.toml unreadable, using defaults: {e}", file=sys.stderr)
    key = os.environ.get("TMDB_API_KEY") or cfg["tmdb"]["api_key"]
    cfg["tmdb"]["api_key"] = key or ""
    return cfg


CFG = load()
for d in (DATA, CACHE):
    d.mkdir(parents=True, exist_ok=True)

if str(ORGANIZER) not in sys.path:
    sys.path.insert(0, str(ORGANIZER))
