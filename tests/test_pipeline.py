"""The whole pipeline (hook line -> stable wait -> identify -> plan -> apply/review -> undo) on a fixture tree.
qBittorrent, TMDB, TVmaze and the library index are stubbed; every path and the DB live in tmp."""
import asyncio, json, time
from pathlib import Path

import pytest

from conftest import media_bytes
from app import filing, library, pipeline, qbit, store, tmdb, tvmaze

H1, H2, H3, H4, H5, H6 = (c * 40 for c in "123456")


def mk(root: Path, rel: str, size=1000):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(media_bytes(rel, size))
    return p


@pytest.fixture
def env(tmp_path, monkeypatch):
    media = tmp_path / "media"
    movies, tv, inc, incomplete = media / "Movies", media / "TV Shows", media / "Incoming", media / ".incomplete"
    for d in (movies, tv, inc, incomplete):
        d.mkdir(parents=True)
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(store, "DB_PATH", data / "dashboard.db")
    store._local.c = None
    for k, v in dict(ROOT=media, MOVIES=movies, TV=tv, INCOMING=inc, INCOMPLETE=incomplete,
                     STOP_DIRS=[media, movies, tv, inc, incomplete], FINISHED=data / "finished.jsonl",
                     JOURNALS=data / "journals", STABLE_SECS=0, AUTO_APPLY=True).items():
        monkeypatch.setattr(pipeline, k, v)
    listed = []

    async def torrents(**_):
        return listed
    monkeypatch.setattr(qbit, "torrents", torrents)
    monkeypatch.setattr(tmdb, "enabled", lambda: True)
    films = {"big buck bunny": [dict(title="Big Buck Bunny", year="2008", tmdb_id=10378)],
             "dune": [dict(title="Dune", year="2021", tmdb_id=438631), dict(title="Dune", year="1984", tmdb_id=841)]}

    async def tsearch(q, media="movie"):
        return films.get(q.lower(), [])
    monkeypatch.setattr(tmdb, "search", tsearch)
    shows = [dict(id=1, name="Some Show", premiered="2020-01-05")]

    async def vsearch(q):
        return [s for s in shows if s["name"].lower() == q.lower()]

    async def vget(url, **_):
        return shows[0]

    async def veps(tid):
        return [dict(season=1, number=n, name=t) for n, t in [(1, "Pilot"), (2, "Two"), (3, "Three")]]
    monkeypatch.setattr(tvmaze, "search", vsearch)
    monkeypatch.setattr(tvmaze, "get", vget)
    monkeypatch.setattr(tvmaze, "episodes_with_specials", veps)
    lib_movies = []
    monkeypatch.setattr(library, "in_library_movie", lambda t, y, tid=None: [m for m in lib_movies if m["title"] == t])
    monkeypatch.setattr(library, "tvmaze_ids", lambda: {})
    monkeypatch.setattr(library, "get", lambda *a, **k: dict(shows={}, movies=[]))
    monkeypatch.setattr(library, "invalidate", lambda: None)

    async def no_llm(names):
        return None
    monkeypatch.setattr(pipeline, "_llm_guess", no_llm)
    pipeline._sig.clear()
    yield dict(media=media, movies=movies, tv=tv, inc=inc, data=data, listed=listed, lib_movies=lib_movies)
    store._local.c = None


def hook_line(env, h, name, category, content_path, save_path):
    with open(env["data"] / "finished.jsonl", "a") as f:
        f.write(json.dumps(dict(hash=h, name=name, category=category, content_path=str(content_path),
                                save_path=str(save_path), tags="dash", ts=time.time())) + "\n")


def run_ticks(n=2):
    for _ in range(n):
        asyncio.run(pipeline.tick())


def intent(h, **kw):
    c = store.db()
    c.execute("insert into intents (hash, kind, category, title, year, show, season, episode, tvmaze_id, tmdb_id,"
              " torrent_name, magnet, ts) values (?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (h, kw.get("kind"), kw.get("category"), kw.get("title"), kw.get("year"), kw.get("show"),
               kw.get("season"), kw.get("episode"), kw.get("tvmaze_id"), None, "", "", time.time()))
    c.commit()


def test_movie_filed_automatically_then_undone(env):
    d = env["movies"] / "Big Buck Bunny"
    mk(d, "Big Buck Bunny.mp4", 5000)
    mk(d, "Big Buck Bunny.en.srt")
    mk(d, "poster.jpg")
    intent(H1, kind="movie", category="movies", title="Big Buck Bunny", year=2008)
    hook_line(env, H1, "Big Buck Bunny", "movies", d, env["movies"])
    hook_line(env, H1, "Big Buck Bunny", "movies", d, env["movies"])          # duplicate line: deduped
    run_ticks()
    it = pipeline.item(H1)
    assert it["state"] == "filed", it["note"]
    f = env["movies"] / "Big Buck Bunny (2008)"
    assert sorted(p.name for p in f.iterdir()) == ["Big Buck Bunny (2008).en.srt", "Big Buck Bunny (2008).mp4"]
    assert not d.exists()
    assert it["filed_to"] == str(f / "Big Buck Bunny (2008).mp4")
    journal = (env["data"] / "journals" / f"{H1}.jsonl").read_text().splitlines()
    assert [json.loads(l)["action"] for l in journal] == ["move", "move", "delete_junk"]
    assert [a["action"] for a in pipeline.actions(H1)] == ["move", "move", "delete_junk"]

    res = pipeline.undo(H1)
    assert res["moved_back"] == 2 and res["junk_not_restored"] == 1
    assert (d / "Big Buck Bunny.mp4").exists() and (d / "Big Buck Bunny.en.srt").exists()
    assert not f.exists()
    assert pipeline.item(H1)["state"] == "undone"


def test_movie_without_intent_confirmed_by_tmdb(env):
    d = env["movies"] / "Big.Buck.Bunny.1080p.x264"
    mk(d, "Big.Buck.Bunny.1080p.x264.mkv")
    hook_line(env, H2, d.name, "movies", d, env["movies"])
    run_ticks()
    it = pipeline.item(H2)
    assert it["state"] == "filed", it["note"]
    assert "TMDB" in it["note"]


def test_ambiguous_movie_goes_to_review(env):
    d = env["movies"] / "Dune.1080p"
    mk(d, "Dune.1080p.mkv")
    hook_line(env, H3, d.name, "movies", d, env["movies"])
    run_ticks()
    it = pipeline.item(H3)
    assert it["state"] == "review"
    assert "2 films titled" in it["note"]
    assert (d / "Dune.1080p.mkv").exists(), "nothing moved"


def test_season_pack_and_duplicate_episode(env):
    d = env["tv"] / "Some.Show.S01.1080p"
    mk(d, "Some.Show.S01E01.1080p.mkv")
    mk(d, "Some.Show.S01E02.1080p.mkv")
    mk(d, "Subs/Some.Show.S01E01.1080p/2_English.srt")
    hook_line(env, H4, d.name, "tv", d, env["tv"])
    run_ticks()
    it = pipeline.item(H4)
    assert it["state"] == "filed", it["note"]
    s1 = env["tv"] / "Some Show (2020)" / "Season 01"
    assert sorted(p.name for p in s1.iterdir()) == [
        "Some Show (2020) - S01E01 - Pilot.en.srt", "Some Show (2020) - S01E01 - Pilot.mkv",
        "Some Show (2020) - S01E02 - Two.mkv"]
    # the same episode again (an upgrade): never auto-filed or deleted
    d2 = env["tv"] / "Some.Show.S01E02.2160p"
    mk(d2, "Some.Show.S01E02.2160p.mkv")
    hook_line(env, H5, d2.name, "tv", d2, env["tv"])
    run_ticks()
    it = pipeline.item(H5)
    assert it["state"] == "review" and "already has S01E02" in it["note"]
    assert (d2 / "Some.Show.S01E02.2160p.mkv").exists()
    assert json.loads(it["plan"])["info"]["duplicates"]


def test_uncategorized_always_reviewed(env):
    f = mk(env["inc"], "Big.Buck.Bunny.2008.mkv")
    hook_line(env, H6, f.name, "", f, env["inc"])
    run_ticks()
    it = pipeline.item(H6)
    assert it["state"] == "review" and "Incoming" in it["note"]
    assert f.exists()


def test_waits_while_qbittorrent_lists_it_and_until_stable(env, monkeypatch):
    d = env["movies"] / "Big Buck Bunny"
    mk(d, "Big Buck Bunny.mp4")
    intent(H1, kind="movie", category="movies", title="Big Buck Bunny", year=2008)
    hook_line(env, H1, "Big Buck Bunny", "movies", d, env["movies"])
    env["listed"].append(dict(hash=H1, content_path=str(d)))
    run_ticks(3)
    it = pipeline.item(H1)
    assert it["state"] == "finished" and "still lists" in it["note"]
    env["listed"].clear()
    monkeypatch.setattr(pipeline, "STABLE_SECS", 3600)
    run_ticks(3)
    assert pipeline.item(H1)["state"] == "finished", "not stable long enough yet"
    monkeypatch.setattr(pipeline, "STABLE_SECS", 0)
    run_ticks(1)
    assert pipeline.item(H1)["state"] == "filed"


def test_wrong_download_for_intent_goes_to_review(env):
    d = env["movies"] / "Elephants.Dream.2006"
    mk(d, "Elephants.Dream.2006.mkv")
    intent(H2, kind="movie", category="movies", title="Big Buck Bunny", year=2008)
    hook_line(env, H2, d.name, "movies", d, env["movies"])
    run_ticks()
    it = pipeline.item(H2)
    assert it["state"] == "review" and "not 'Big Buck Bunny'" in it["note"]


def test_never_files_from_incomplete(env):
    inc = env["media"] / ".incomplete" / "Big Buck Bunny"
    mk(inc, "Big Buck Bunny.mp4")
    hook_line(env, H3, "Big Buck Bunny", "movies", inc, env["media"] / ".incomplete")
    run_ticks()
    it = pipeline.item(H3)
    assert it["state"] == "finished"
    assert (inc / "Big Buck Bunny.mp4").exists()


# ---------------------------------------------------------------- review queue
def _dup_movie(env):
    old = mk(env["movies"], "Big Buck Bunny (2008)/Big Buck Bunny (2008).mp4", 3000)
    env["lib_movies"].append(dict(title="Big Buck Bunny", year=2008, file=str(old), res="720p", size=3000))
    d = env["movies"] / "Big.Buck.Bunny.2160p"
    mk(d, "Big.Buck.Bunny.2160p.mkv", 9000)
    mk(d, "Big.Buck.Bunny.2160p.en.srt")
    intent(H1, kind="movie", category="movies", title="Big Buck Bunny", year=2008)
    hook_line(env, H1, d.name, "movies", d, env["movies"])
    run_ticks()
    it = pipeline.item(H1)
    assert it["state"] == "review" and "already has" in it["note"]
    return old, d


def test_review_keep_both_as_editions(env):
    old, d = _dup_movie(env)
    body = dict(resolutions={str(d / "Big.Buck.Bunny.2160p.mkv"): "both"}, labels={str(d / "Big.Buck.Bunny.2160p.mkv"): "4K"})
    prev = asyncio.run(pipeline.preview(H1, body))
    assert len(prev["compare"]) == 1 and prev["compare"][0]["new"]["exists"]
    asyncio.run(pipeline.apply_reviewed(H1, body))
    f = old.parent
    assert sorted(p.name for p in f.iterdir()) == ["Big Buck Bunny (2008) {edition-4K}.en.srt",
                                                  "Big Buck Bunny (2008) {edition-4K}.mkv", "Big Buck Bunny (2008).mp4"]
    assert pipeline.item(H1)["state"] == "filed"


def test_review_replace_needs_confirm_then_replaces(env):
    old, d = _dup_movie(env)
    body = dict(resolutions={str(d / "Big.Buck.Bunny.2160p.mkv"): "replace"})
    with pytest.raises(ValueError, match="confirm"):
        asyncio.run(pipeline.apply_reviewed(H1, body))
    assert old.exists()
    asyncio.run(pipeline.apply_reviewed(H1, dict(body, confirm="delete duplicates")))
    assert sorted(p.name for p in old.parent.iterdir()) == ["Big Buck Bunny (2008).en.srt", "Big Buck Bunny (2008).mkv"]
    acts = [a["action"] for a in pipeline.actions(H1)]
    assert "delete_dupe" in acts


def test_review_keep_old_deletes_the_download(env):
    old, d = _dup_movie(env)
    asyncio.run(pipeline.apply_reviewed(H1, dict(resolutions={str(d / "Big.Buck.Bunny.2160p.mkv"): "keep_old"},
                                                 confirm="delete duplicates")))
    assert old.exists() and not d.exists()
    assert "kept the library's copy" in pipeline.item(H1)["note"]


def test_review_unresolved_duplicate_refuses(env):
    old, d = _dup_movie(env)
    with pytest.raises(ValueError, match="choose what to do"):
        asyncio.run(pipeline.apply_reviewed(H1, {}))


def test_review_override_identity_for_uncategorized(env):
    f = mk(env["inc"], "bbb_final_v2.mkv")
    hook_line(env, H6, f.name, "", f, env["inc"])
    run_ticks()
    assert pipeline.item(H6)["state"] == "review"
    body = dict(override=dict(kind="movie", title="Big Buck Bunny", year="2008"))
    prev = asyncio.run(pipeline.preview(H6, body))
    assert prev["blockers"] == [] and prev["rows"][0]["dst"].endswith("Movies/Big Buck Bunny (2008)/Big Buck Bunny (2008).mkv")
    asyncio.run(pipeline.apply_reviewed(H6, body))
    assert (env["movies"] / "Big Buck Bunny (2008)" / "Big Buck Bunny (2008).mkv").exists()


def test_review_force_episode_number(env):
    d = env["tv"] / "some show pilot"
    mk(d, "pilot final.mkv")
    hook_line(env, H5, d.name, "tv", d, env["tv"])
    run_ticks()
    assert pipeline.item(H5)["state"] == "review"
    body = dict(override=dict(kind="tv", show="Some Show", season=1, episode=1))
    asyncio.run(pipeline.apply_reviewed(H5, body))
    assert (env["tv"] / "Some Show (2020)" / "Season 01" / "Some Show (2020) - S01E01 - Pilot.mkv").exists()


def test_archive_extracted_and_verified(env, tmp_path):
    import shutil, subprocess
    if not shutil.which("7z"):
        pytest.skip("7z not installed")
    src = tmp_path / "pack"
    import os
    (src).mkdir(parents=True)
    (src / "Big.Buck.Bunny.2008.mkv").write_bytes(b"\x1aE\xdf\xa3\x80\x18S\x80g\x5f\x40" + os.urandom(8000))
    d = env["movies"] / "Big.Buck.Bunny.2008.ZIPPED"
    d.mkdir()
    subprocess.run(["7z", "a", "-v2k", str(d / "bbb.7z"), str(src / "Big.Buck.Bunny.2008.mkv")], check=True,
                   capture_output=True)
    assert len(list(d.iterdir())) > 1, "multi-volume set"
    intent(H2, kind="movie", category="movies", title="Big Buck Bunny", year=2008)
    hook_line(env, H2, d.name, "movies", d, env["movies"])
    run_ticks()
    it = pipeline.item(H2)
    assert it["state"] == "filed", it["note"]
    assert (env["movies"] / "Big Buck Bunny (2008)" / "Big Buck Bunny (2008).mkv").read_bytes() == (src / "Big.Buck.Bunny.2008.mkv").read_bytes()
    assert not d.exists(), "archives deleted after verified extraction, folder pruned"


def test_unplayable_download_goes_to_review_and_can_still_be_filed(env, monkeypatch):
    from app import playtest
    monkeypatch.setattr(playtest, "problem", lambda p: "nothing plays at the start")
    d = env["movies"] / "Big Buck Bunny"
    mk(d, "Big Buck Bunny.mp4", 5000)
    intent(H1, kind="movie", category="movies", title="Big Buck Bunny", year=2008)
    hook_line(env, H1, "Big Buck Bunny", "movies", d, env["movies"])
    run_ticks()
    it = pipeline.item(H1)
    assert it["state"] == "review" and "may not play" in it["note"] and (d / "Big Buck Bunny.mp4").exists()
    asyncio.run(pipeline.apply_reviewed(H1, dict(override=dict(kind="movie", title="Big Buck Bunny", year="2008"))))
    assert pipeline.item(H1)["state"] == "filed"
