"""The download filter: what qBittorrent is told, for torrents added here and elsewhere."""
import asyncio

import pytest

from app import qbit, store
from app.config import CFG

H = "a" * 40
P = CFG["paths"]


@pytest.fixture
def qb(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "dashboard.db")
    store._local.c = None
    qbit._trimmed.clear(); qbit.blocked.clear(); qbit._last.clear()
    s = dict(files=[], calls=[], torrent=dict(hash=H, name="Film", progress=0, state="metaDL", save_path=P["movies"]))

    async def get(path, **_):
        return [s["torrent"]] if path == "/torrents/info" else s["files"]

    async def post(path, **data):
        s["calls"].append((path, data))
        return "Ok."
    monkeypatch.setattr(qbit, "get", get)
    monkeypatch.setattr(qbit, "post", post)
    yield s
    store._local.c = None


def poll(s, **torrent):
    s["torrent"].update(torrent)
    s["calls"].clear()
    asyncio.run(qbit.poll_once())
    return [(p.rsplit("/", 1)[-1], d.get("id")) for p, d in s["calls"]]


FILES = [dict(index=0, name="Film/setup.exe", size=9), dict(index=1, name="Film/film.mkv", size=2**30),
         dict(index=2, name="Film/film.srt", size=9)]


def test_added_here_starts_only_after_the_filter(qb):
    asyncio.run(qbit.add("magnet:?", "movies", H))
    assert qb["calls"][0][1]["stopCondition"] == "MetadataReceived"
    assert poll(qb) == []                                   # no file list yet
    qb["files"] = [dict(f) for f in FILES]
    assert poll(qb, state="queuedDL") == [("filePrio", "0")]    # file list just arrived, not paused yet
    qb["files"][0]["priority"] = 0
    assert poll(qb, state="pausedDL") == [("resume", None)]
    assert poll(qb, state="downloading") == []


def test_paused_by_you_is_filtered_but_not_started(qb):
    asyncio.run(qbit.add("magnet:?", "movies", H))
    store.kv_set(f"hold:{H}", False)
    qb["files"] = FILES
    assert poll(qb, state="pausedDL") == [("filePrio", "0")]


def test_no_video_stays_paused(qb):
    asyncio.run(qbit.add("magnet:?", "movies", H))
    qb["files"] = FILES[:1]
    assert poll(qb, state="pausedDL") == [("pause", None)]
    assert "setup.exe" in qbit.blocked[H]
    assert poll(qb) == []
    assert poll(qb, state="downloading") == [("pause", None)]


def test_added_in_qbittorrent(qb):
    qb["files"] = FILES
    assert poll(qb, state="downloading", save_path=P["tv"]) == [("filePrio", "0")]
    qbit._trimmed.clear()
    assert poll(qb, save_path="/home/me/isos") == []        # not media: left alone
