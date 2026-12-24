"""Tests never read or write the real config, data or media: point the app at a throwaway home first."""
import os, tempfile
from pathlib import Path

import pytest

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


def media_bytes(name, size=1000):
    """Dummy contents that pass for the kind of file the name says (see app/sniff.py)."""
    ext = Path(name).suffix.lower()
    head = {".srt": b"1\n00:00:01,000 --> 00:00:02,000\nHi\n", ".idx": b"# VobSub index file, v7\n",
            ".ass": b"[Script Info]\n", ".sub": b"{1}{20}Hi\n", ".mp4": b"\0\0\0\x18ftypisom".ljust(24, b"\0") + b"\0\0\0\0mdat",
            ".avi": b"RIFF\0\0\0\0AVI "}.get(ext, b"\x1aE\xdf\xa3")
    return head.ljust(size, b"\n" if ext in (".srt", ".idx", ".ass", ".sub") else b"\0")


@pytest.fixture(autouse=True)
def dummy_videos_play(monkeypatch):
    """The tests' videos are a header and padding. test_playtest.py uses real ones."""
    from app import playtest
    monkeypatch.setattr(playtest, "problem", lambda p: None)
