"""Tests never read or write the real config, data or media: point the app at a throwaway home first."""
import os, tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="media-dashboard-tests-"))
os.environ["MEDIA_DASHBOARD_CONFIG_DIR"] = str(_tmp / "config")
os.environ["MEDIA_DASHBOARD_DATA"] = str(_tmp / "data")
(_tmp / "config").mkdir()
(_tmp / "config" / "config.toml").write_text(f'''
[paths]
media_root = "{_tmp}/media"
movies = "{_tmp}/media/Movies"
tv = "{_tmp}/media/TV Shows"
incoming = "{_tmp}/media/Incoming"
incomplete = "{_tmp}/media/.incomplete"
[plex]
db_dir = "{_tmp}/plex"
''')
