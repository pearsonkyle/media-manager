"""AniList mapping and caching (no network)."""
import asyncio, json, time

from app import anilist


def test_card_mapping():
    m = dict(id=154587, idMal=52991, siteUrl="https://anilist.co/anime/154587",
             title=dict(romaji="Sousou no Frieren", english="Frieren: Beyond Journey's End", native="葬送のフリーレン"),
             format="TV", status="FINISHED", episodes=28, seasonYear=2023, averageScore=90, genres=["Adventure"],
             coverImage=dict(extraLarge="https://s4.anilist.co/x.jpg"), studios=dict(nodes=[dict(name="MADHOUSE")]),
             nextAiringEpisode=None, popularity=500000)
    c = anilist.card(m)
    assert c["title"] == "Frieren: Beyond Journey's End" and c["romaji"] == "Sousou no Frieren"
    assert c["kind"] == "tv" and c["rating"] == 9.0 and c["year"] == "2023" and c["network"] == "TV · MADHOUSE"
    assert anilist.card(dict(m, format="MOVIE", title=dict(romaji="Sen to Chihiro"), averageScore=None))["kind"] == "movie"


def test_season_now_wraps_the_year(monkeypatch):
    monkeypatch.setattr(time, "localtime", lambda *a: time.struct_time((2026, 12, 11, 0, 0, 0, 4, 345, 0)))
    assert anilist.season_now() == ("FALL", 2026)
    assert anilist.season_now(1) == ("WINTER", 2027)


def test_rate_limited_request_falls_back_to_stale_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(anilist, "DIR", tmp_path)
    q, v = "query { x }", {"a": 1}
    import hashlib
    key = hashlib.sha256(json.dumps([q, v], sort_keys=True).encode()).hexdigest()
    (tmp_path / f"{key}.json").write_text(json.dumps({"ts": 0, "data": {"cached": True}}))

    class R:
        status_code = 429
        headers = {"Retry-After": "30"}

    class C:
        def __init__(self, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, *a, **k): return R()
    monkeypatch.setattr(anilist.httpx, "AsyncClient", C)
    monkeypatch.setattr(anilist, "MIN_GAP", 0)
    assert asyncio.run(anilist.query(q, v, ttl=60)) == {"cached": True}
