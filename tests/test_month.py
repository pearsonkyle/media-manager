"""Trending this month: Simkl's ranking, TMDB's cards, and what happens when Simkl is down."""
import asyncio

import pytest

from app import simkl, tmdb


@pytest.fixture
def net(tmp_path, monkeypatch):
    s = dict(down=False, fetches=0)

    async def fetch(kind):
        s["fetches"] += 1
        if s["down"]:
            raise simkl.SimklError("down")
        return [dict(ids=dict(tmdb="2")), dict(ids={}), dict(ids=dict(tmdb="1"))] if kind == "tv" else [dict(ids=dict(tmdb="7"))]

    async def get(path, params=None, ttl=0):
        kind, tid = path.split("/")[-2:]
        if kind == "discover":
            return dict(results=[dict(id=99, title="popular", name="popular")])
        return dict(id=int(tid), title=f"{kind}{tid}", name=f"{kind}{tid}")

    async def genres(_):
        return {}
    monkeypatch.setattr(simkl, "CACHE", tmp_path)
    monkeypatch.setattr(simkl, "_fetch", fetch)
    monkeypatch.setattr(tmdb, "get", get)
    monkeypatch.setattr(tmdb, "genres", genres)
    return s


def titles(*a):
    cards, source = asyncio.run(tmdb.month(*a))
    return [c["title"] for c in cards], source


def test_ranked_by_simkl_films_and_series_alternate(net):
    assert titles("all") == (["movie7", "tv2", "tv1"], "simkl")
    assert titles("tv", 2) == ([], "simkl")
    assert net["fetches"] == 2, "cached"


def test_simkl_down(net, monkeypatch):
    net["down"] = True
    assert titles("tv") == (["popular"], "tmdb")
    net["down"] = False
    assert titles("tv")[1] == "simkl"
    net["down"] = True
    monkeypatch.setattr(simkl, "TTL", 0)
    assert titles("tv") == (["tv2", "tv1"], "simkl"), "keeps using the last list"
