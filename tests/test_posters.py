"""Library posters come from Plex's files and keep working from the stored thumbnail."""
from pathlib import Path

import pytest
from PIL import Image

from app import posters

HASH = "ab" + "c" * 38


@pytest.fixture
def plex_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(posters, "PLEX", tmp_path / "plex")
    monkeypatch.setattr(posters, "DIR", tmp_path / "cache")
    entry = dict(id=7, hash=HASH, thumb="metadata://posters/agent_1")
    monkeypatch.setattr(posters.plex, "snapshot", lambda: dict(shows={}, movies=[entry]))
    f = tmp_path / "plex" / "Metadata" / "Movies" / "a" / f"{HASH[1:]}.bundle" / "Contents" / "_combined" / "posters"
    f.mkdir(parents=True)
    Image.new("RGB", (1000, 1500), "red").save(f / "agent_1", "PNG")
    return dict(entry=entry, file=f / "agent_1")


def test_thumbnail_is_small_and_survives_losing_the_original(plex_dir):
    out = posters.thumbnail("movie", 7)
    with Image.open(out) as im:
        assert im.size == (342, 513)
    plex_dir["file"].unlink()
    assert posters.thumbnail("movie", 7) == out
    assert posters.url("movie", 7).startswith("/api/library/poster/movie/7?size=sm&v=")


def test_nothing_to_show(plex_dir):
    assert posters.url("movie", 999) is None
    assert posters.thumbnail("movie", 7, "huge") is None
    assert posters.show_url("dir:Some Show") is None
    plex_dir["file"].unlink()
    assert posters.url("movie", 7) is None          # caller keeps the online image


def test_never_reads_outside_plex(plex_dir, tmp_path):
    secret = tmp_path / "secret"
    secret.write_text("x")
    plex_dir["file"].unlink()
    plex_dir["file"].symlink_to(secret)
    assert posters.source("movie", plex_dir["entry"]) is None
