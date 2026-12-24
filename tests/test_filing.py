"""Naming and filing on fixture trees in pytest's tmp dirs - never the real drive."""
import json
from pathlib import Path

import pytest

from app import filing as F
from conftest import media_bytes


def mk(root: Path, rel: str, size=1000, data=None):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data if data is not None else media_bytes(rel, size))
    return p


@pytest.fixture
def lib(tmp_path):
    media = tmp_path / "media"
    for d in ("Movies", "TV Shows", "Incoming"):
        (media / d).mkdir(parents=True)
    assert "/mnt/media" not in str(media)
    return dict(root=media, movies=media / "Movies", tv=media / "TV Shows", incoming=media / "Incoming",
                stop=[media, media / "Movies", media / "TV Shows", media / "Incoming"])


def rows(plan, action=None):
    return [(r["action"], Path(r["src"]).name, r["dst"]) for r in plan.rows if action in (None, r["action"])]


def dst_of(plan, name):
    return next(Path(r["dst"]) for r in plan.rows if Path(r["src"]).name == name and r["action"] == "move")


# ---------------------------------------------------------------- movies
def test_movie_with_sample_nfo_poster_and_subs(lib):
    d = lib["movies"] / "Big.Buck.Bunny.2008.1080p.BluRay.x264-GRP"
    mk(d, "Big.Buck.Bunny.2008.1080p.BluRay.x264-GRP.mkv", 5000)
    mk(d, "Sample/big.buck.bunny.sample.mkv", 100)
    mk(d, "Big.Buck.Bunny.nfo")
    mk(d, "poster.jpg")
    mk(d, "RARBG.com.mp4", 100)
    mk(d, "Subs/English.srt")
    mk(d, "Subs/2_English.srt")
    mk(d, "Subs/Spanish.srt")
    plan = F.plan_movie(d, "Big Buck Bunny", 2008, lib["movies"])
    assert plan.blockers == []
    folder = lib["movies"] / "Big Buck Bunny (2008)"
    assert dst_of(plan, "Big.Buck.Bunny.2008.1080p.BluRay.x264-GRP.mkv") == folder / "Big Buck Bunny (2008).mkv"
    assert dst_of(plan, "English.srt") == folder / "Big Buck Bunny (2008).en.srt"
    assert dst_of(plan, "2_English.srt") == folder / "Big Buck Bunny (2008).2.en.srt"
    assert dst_of(plan, "Spanish.srt") == folder / "Big Buck Bunny (2008).es.srt"
    junk = {n for a, n, _ in rows(plan, "delete_junk")}
    assert junk == {"big.buck.bunny.sample.mkv", "Big.Buck.Bunny.nfo", "poster.jpg", "RARBG.com.mp4"}

    done = F.apply_rows(plan.rows, d, lib["stop"], lib["root"] / "j.jsonl")
    assert len(done) == len(plan.rows)
    assert sorted(p.name for p in folder.iterdir()) == [
        "Big Buck Bunny (2008).2.en.srt", "Big Buck Bunny (2008).en.srt", "Big Buck Bunny (2008).es.srt",
        "Big Buck Bunny (2008).mkv"]
    assert not d.exists(), "the emptied download folder is pruned"
    assert lib["movies"].exists()
    journal = [json.loads(l) for l in open(lib["root"] / "j.jsonl")]
    assert all(set(j) == {"action", "src", "dst"} for j in journal), "organizer journal format"

    back, problems = F.undo_moves([r for r in done if r["action"] == "move"], lib["stop"])
    assert problems == [] and back == 4
    assert (d / "Big.Buck.Bunny.2008.1080p.BluRay.x264-GRP.mkv").exists()
    assert not folder.exists(), "undo prunes the folder it created"


def test_single_file_movie_in_category_root(lib):
    f = mk(lib["movies"], "Some.Film.2015.720p.WEB.x264.mp4")
    plan = F.plan_movie(f, "Some Film", 2015, lib["movies"])
    assert plan.blockers == []
    assert dst_of(plan, f.name) == lib["movies"] / "Some Film (2015)" / "Some Film (2015).mp4"
    F.apply_rows(plan.rows, f, lib["stop"], lib["root"] / "j.jsonl")
    assert lib["movies"].is_dir() and (lib["movies"] / "Some Film (2015)" / "Some Film (2015).mp4").exists()


def test_exfat_illegal_title(lib):
    d = lib["movies"] / "Mission.Impossible.Dead.Reckoning.2023"
    mk(d, "mi7.mkv")
    plan = F.plan_movie(d, "Mission: Impossible - Dead Reckoning Part One", 2023, lib["movies"])
    dst = dst_of(plan, "mi7.mkv")
    assert dst.name == "Mission - Impossible - Dead Reckoning Part One (2023).mkv"
    assert ":" not in str(dst.relative_to(lib["movies"]))
    plan = F.plan_movie(d, 'What? "Is" <This>|*', 2001, lib["movies"])
    assert dst_of(plan, "mi7.mkv").name == "What Is This (2001).mkv"


def test_multipart_movie(lib):
    d = lib["movies"] / "Long.Movie.1990.DVDRip"
    mk(d, "Long.Movie.1990.CD1.avi")
    mk(d, "Long.Movie.1990.CD2.avi")
    mk(d, "Long.Movie.1990.CD1.srt")
    plan = F.plan_movie(d, "Long Movie", 1990, lib["movies"])
    assert plan.blockers == []
    f = lib["movies"] / "Long Movie (1990)"
    assert dst_of(plan, "Long.Movie.1990.CD1.avi") == f / "Long Movie (1990) - pt1.avi"
    assert dst_of(plan, "Long.Movie.1990.CD2.avi") == f / "Long Movie (1990) - pt2.avi"
    assert dst_of(plan, "Long.Movie.1990.CD1.srt") == f / "Long Movie (1990) - pt1.srt"


def test_two_unnumbered_videos_go_to_review(lib):
    d = lib["movies"] / "Two.Films.Pack"
    mk(d, "First.Film.2001.mkv")
    mk(d, "Second.Film.2003.mkv")
    plan = F.plan_movie(d, "First Film", 2001, lib["movies"])
    assert any("can't tell which one" in b for b in plan.blockers)


def test_extras_folder(lib):
    d = lib["movies"] / "Arrival.2016.1080p"
    mk(d, "Arrival.2016.1080p.mkv")
    mk(d, "Featurettes/Making Contact.mkv")
    mk(d, "Extras/Behind the Scenes - The Language.mkv")
    mk(d, "Extras/Theatrical Trailer.mp4")
    mk(d, "Bonus/Something Else.mkv")
    plan = F.plan_movie(d, "Arrival", 2016, lib["movies"])
    assert plan.blockers == []
    f = lib["movies"] / "Arrival (2016)"
    assert dst_of(plan, "Making Contact.mkv") == f / "Featurettes" / "Making Contact.mkv"
    assert dst_of(plan, "Behind the Scenes - The Language.mkv") == f / "Behind The Scenes" / "Behind the Scenes - The Language.mkv"
    assert dst_of(plan, "Theatrical Trailer.mp4") == f / "Trailers" / "Theatrical Trailer.mp4"
    assert dst_of(plan, "Something Else.mkv") == f / "Other" / "Something Else.mkv"
    assert dst_of(plan, "Arrival.2016.1080p.mkv") == f / "Arrival (2016).mkv"


def test_case_only_collision_reuses_existing_folder(lib):
    old = lib["movies"] / "big buck bunny (2008)"            # existing folder, different case, no video
    mk(old, "Trailers/teaser.mp4")
    d = lib["movies"] / "BBB.2008"
    mk(d, "bbb.mp4")
    plan = F.plan_movie(d, "Big Buck Bunny", 2008, lib["movies"])
    assert plan.blockers == []
    assert dst_of(plan, "bbb.mp4") == old / "big buck bunny (2008).mp4", "reuses the existing folder's spelling"


def test_case_only_file_collision_blocks(lib):
    old = lib["movies"] / "Big Buck Bunny (2008)"
    mk(old, "big buck bunny (2008).MP4")
    d = lib["movies"] / "BBB.2008"
    mk(d, "bbb.mp4")
    plan = F.plan_movie(d, "Big Buck Bunny", 2008, lib["movies"])
    assert plan.blockers, "an existing video that differs only in case must not be overwritten"
    assert plan.info.get("duplicates")


def test_existing_movie_is_a_duplicate(lib):
    d = lib["movies"] / "Matrix.1999.2160p"
    mk(d, "Matrix.1999.2160p.mkv")
    have = lambda t, y: [dict(file="/elsewhere/The Matrix (1999)/The Matrix (1999).mkv", res="720p", size=1)]
    plan = F.plan_movie(d, "The Matrix", 1999, lib["movies"], have=have)
    assert any("already has" in b for b in plan.blockers)
    assert not any(r["action"].startswith("delete") and r["src"].endswith(".mkv") for r in plan.rows), \
        "duplicates are never deleted automatically"


# ---------------------------------------------------------------- TV
EPS = {(1, 1): "Pilot", (1, 2): "The Return (1)", (1, 3): "The Return (2)", (1, 4): "Four: The Sequel"}


def test_season_pack_with_subs_folder(lib):
    d = lib["tv"] / "Some.Show.S01.1080p.WEB-DL.x264-GRP"
    for e in (1, 4):
        stem = f"Some.Show.S01E{e:02d}.1080p.WEB-DL.x264-GRP"
        mk(d, stem + ".mkv")
        mk(d, f"Subs/{stem}/2_English.srt")
        mk(d, f"Subs/{stem}/3_English.srt")
        mk(d, f"Subs/{stem}/14_French.srt")
    mk(d, "RARBG_DO_NOT_MIRROR.exe")
    mk(d, "Some.Show.S01.nfo")
    show = lib["tv"] / "Some Show (2020)"
    plan = F.plan_tv(d, show, EPS)
    assert plan.blockers == []
    s1 = show / "Season 01"
    assert dst_of(plan, "Some.Show.S01E01.1080p.WEB-DL.x264-GRP.mkv") == s1 / "Some Show (2020) - S01E01 - Pilot.mkv"
    e4 = "Some Show (2020) - S01E04 - Four - The Sequel"
    assert dst_of(plan, "Some.Show.S01E04.1080p.WEB-DL.x264-GRP.mkv") == s1 / f"{e4}.mkv"
    subs = sorted(Path(r["dst"]).name for r in plan.rows if r["dst"].endswith(".srt"))
    assert f"{e4}.en.srt" in subs and f"{e4}.2.en.srt" in subs and f"{e4}.fr.srt" in subs
    assert {n for _, n, _ in rows(plan, "delete_junk")} == {"RARBG_DO_NOT_MIRROR.exe", "Some.Show.S01.nfo"}
    F.apply_rows(plan.rows, d, lib["stop"], lib["root"] / "j.jsonl")
    assert not d.exists()
    assert len(list(s1.iterdir())) == 8


def test_double_episode(lib):
    d = lib["tv"] / "Some.Show.S01E02E03.720p.HDTV"
    mk(d, "Some.Show.S01E02E03.720p.HDTV.mkv")
    plan = F.plan_tv(d, lib["tv"] / "Some Show (2020)", EPS)
    assert plan.blockers == []
    assert dst_of(plan, "Some.Show.S01E02E03.720p.HDTV.mkv").name == "Some Show (2020) - S01E02-E03 - The Return.mkv"
    d2 = lib["tv"] / "x"
    mk(d2, "Some Show - 1x02-03.mkv")
    plan = F.plan_tv(d2, lib["tv"] / "Some Show (2020)", EPS)
    assert dst_of(plan, "Some Show - 1x02-03.mkv").name.startswith("Some Show (2020) - S01E02-E03")


def test_existing_episode_goes_to_review(lib):
    show = lib["tv"] / "Some Show (2020)"
    mk(show, "Season 01/Some Show (2020) - S01E01 - Pilot.mkv")
    d = lib["tv"] / "Some.Show.S01E01.1080p"
    mk(d, "Some.Show.S01E01.1080p.mkv")
    plan = F.plan_tv(d, show, EPS)
    assert plan.blockers, "same name already on disk"
    have = lambda s, e: [dict(file=str(show / "Season 01" / "old name.mkv"))] if (s, e) == (1, 1) else []
    d2 = lib["tv"] / "Some.Show.S01E01.2160p"
    mk(d2, "Some.Show.S01E01.2160p.mkv")
    plan = F.plan_tv(d2, lib["tv"] / "Other (2020)", EPS, have_episode=have)
    assert any("already has S01E01" in b for b in plan.blockers)


def test_year_season_show(lib):
    show = lib["tv"] / "Looney Tunes (1929)"
    mk(show, "Season 1930/Looney Tunes (1929) - S1930E01 - Sinkin' in the Bathtub.mkv")
    d = lib["tv"] / "Looney.Tunes.S1930E02"
    mk(d, "Looney.Tunes.S1930E02.Congo.Jazz.mkv")
    eps = {(1930, 1): "Sinkin' in the Bathtub", (1930, 2): "Congo Jazz"}
    plan = F.plan_tv(d, show, eps)
    assert plan.blockers == []
    assert dst_of(plan, "Looney.Tunes.S1930E02.Congo.Jazz.mkv") == \
        show / "Season 1930" / "Looney Tunes (1929) - S1930E02 - Congo Jazz.mkv"


def test_specials_go_to_season_00(lib):
    d = lib["tv"] / "Some.Show.S00E01"
    mk(d, "Some.Show.S00E01.Christmas.mkv")
    plan = F.plan_tv(d, lib["tv"] / "Some Show (2020)", {(0, 1): "Christmas Special"})
    assert dst_of(plan, "Some.Show.S00E01.Christmas.mkv").parent.name == "Season 00"


def test_unknown_episode_and_wrong_request_block(lib):
    d = lib["tv"] / "Some.Show.S01E09"
    mk(d, "Some.Show.S01E09.mkv")
    plan = F.plan_tv(d, lib["tv"] / "Some Show (2020)", EPS)
    assert any("isn't on TVmaze" in b for b in plan.blockers)
    d2 = lib["tv"] / "Some.Show.S01E04"
    mk(d2, "Some.Show.S01E04.mkv")
    plan = F.plan_tv(d2, lib["tv"] / "Some Show (2020)", EPS, expect=(1, 2))
    assert any("you asked for episode 2" in b for b in plan.blockers)


def test_existing_season_folder_case_is_reused(lib):
    show = lib["tv"] / "Some Show (2020)"
    mk(show, "season 01/keep.txt")
    d = lib["tv"] / "Some.Show.S01E02"
    mk(d, "Some.Show.S01E02.mkv")
    plan = F.plan_tv(d, show, EPS)
    assert dst_of(plan, "Some.Show.S01E02.mkv").parent.name == "season 01"


def test_unrecognized_files_and_archives_block(lib):
    d = lib["movies"] / "Odd.2001"
    mk(d, "Odd.2001.mkv")
    mk(d, "Odd.2001.mka")
    plan = F.plan_movie(d, "Odd", 2001, lib["movies"])
    assert any("left in place" in b for b in plan.blockers)
    d2 = lib["movies"] / "Packed.2002"
    mk(d2, "packed.rar")
    mk(d2, "packed.r00")
    plan = F.plan_movie(d2, "Packed", 2002, lib["movies"])
    assert any("archives" in b for b in plan.blockers)


# ---------------------------------------------------------------- apply safety
def test_apply_refuses_paths_outside_the_download(lib):
    d = lib["movies"] / "A.2001"
    mk(d, "a.mkv")
    other = mk(lib["movies"], "Unrelated (1999)/Unrelated (1999).mkv")
    bad = [dict(action="delete_junk", src=str(other), dst="", note="")]
    with pytest.raises(F.ApplyError):
        F.apply_rows(bad, d, lib["stop"], lib["root"] / "j.jsonl")
    assert other.exists()


def test_apply_rolls_back_on_collision(lib):
    d = lib["movies"] / "A.2001"
    a = mk(d, "a.mkv")
    s = mk(d, "a.srt")
    junk = mk(d, "a.nfo")
    rows_ = [dict(action="move", src=str(a), dst=str(lib["movies"] / "A (2001)" / "A (2001).mkv"), note=""),
             dict(action="move", src=str(s), dst=str(lib["movies"] / "A (2001)" / "A (2001).en.srt"), note=""),
             dict(action="delete_junk", src=str(junk), dst="", note="")]
    mk(lib["movies"], "A (2001)/A (2001).EN.srt")          # appears between plan and apply (case-only clash)
    with pytest.raises(F.ApplyError, match="rolled back 1"):
        F.apply_rows(rows_, d, lib["stop"], lib["root"] / "j.jsonl")
    assert a.exists() and s.exists() and junk.exists(), "nothing deleted, first move undone"


def test_undo_case_only_rename(lib):
    f = mk(lib["movies"], "Film (2000)/film (2000).mkv")
    d = lib["movies"] / "Film (2000)"
    rows_ = [dict(action="move", src=str(f), dst=str(d / "Film (2000).mkv"), note="")]
    done = F.apply_rows(rows_, d, lib["stop"], lib["root"] / "j.jsonl")
    assert [p.name for p in d.iterdir()] == ["Film (2000).mkv"]
    back, problems = F.undo_moves(done, lib["stop"])
    assert back == 1 and problems == []
    assert [p.name for p in d.iterdir()] == ["film (2000).mkv"]


def test_wanted_files_skips_junk_keeps_video_and_subs():
    from app.filing import wanted_files
    MB = 2**20
    files = [(0, "Movie.2020.1080p/Movie.2020.1080p.mkv", 4000 * MB),
             (1, "Movie.2020.1080p/Movie.2020.1080p.nfo", 1000),
             (2, "Movie.2020.1080p/Sample/movie-sample.mkv", 50 * MB),
             (3, "Movie.2020.1080p/Subs/2_English.srt", 80_000),
             (4, "Movie.2020.1080p/RARBG.txt", 30),
             (5, "Movie.2020.1080p/www.YTS.MX.jpg", 50_000),
             (6, "Movie.2020.1080p/RARBG_DO_NOT_MIRROR.exe", 99_000),
             (7, "Movie.2020.1080p/Featurettes/Making Of.mkv", 700 * MB)]
    keep, skip = wanted_files(files)
    assert keep == [0, 3, 7] and skip == [1, 2, 4, 5, 6]


def test_wanted_files_wants_nothing_without_a_video():
    from app.filing import wanted_files
    rar = [(0, "Show.S01/show.s01.rar", 50 * 2**20), (1, "Show.S01/show.s01.r00", 50 * 2**20), (2, "Show.S01/show.nfo", 100)]
    assert wanted_files(rar) == ([], [0, 1, 2])
    assert wanted_files([(0, "Movie.2020.mp4.exe", 900 * 2**20), (1, "Subs/en.srt", 100)]) == ([], [0, 1])


@pytest.mark.parametrize("name", ["a.mp4.exe", "a.EXE", "a.exe.!qB", "a.mkv.lnk", "a.scr", "a.iso", "a.zip", "a.js", "a", "a.mkv "])
def test_only_media_extensions_are_wanted(name):
    from app.filing import wanted_files
    assert wanted_files([(0, "d/film.mkv", 2**30), (1, "d/" + name, 2**20)]) == ([0], [1])


def test_program_renamed_to_video_is_not_filed(tmp_path):
    p = tmp_path / "Film.2020.mkv"
    p.write_bytes(b"MZ\x90\x00" + b"\0" * 100)
    c = F.classify(tmp_path)
    assert c["videos"] == [] and c["fake"] == [(p, "is really a Windows program")]
    plan = F.plan_movie(tmp_path, "Film", 2020, tmp_path / "Movies")
    assert not any(r["src"] == str(p) for r in plan.rows), "can't be filed, even after review"
    assert any("Windows program" in b for b in plan.blockers)


def test_archive_with_a_program_is_not_extracted(tmp_path):
    import shutil, subprocess
    if not shutil.which("7z"):
        pytest.skip("7z not installed")
    src = tmp_path / "src"; src.mkdir()
    (src / "film.mkv").write_bytes(b"\0" * 100)
    (src / "codec.exe").write_bytes(b"MZ")
    d = tmp_path / "dl"; d.mkdir()
    subprocess.run(["7z", "a", str(d / "film.7z"), str(src / "film.mkv"), str(src / "codec.exe")], check=True, capture_output=True)
    ok, msg, _ = F.extract_archives(F.classify(d), d)
    assert not ok and "codec.exe" in msg
    assert [p.name for p in d.iterdir()] == ["film.7z"]


def test_collapse_reuploads_keeps_best_seeded_copy():
    from app.torrents import collapse_reuploads
    GB = 1_000_000_000
    items = [dict(name="Show.S01.1080p-GRP", size=4 * GB, seeders=3, leechers=9),
             dict(name="Show S01 1080p GRP", size=int(4.02 * GB), seeders=30, leechers=1),
             dict(name="Movie (2023)", size=int(1.7 * GB), seeders=18, leechers=0),   # YTS 720p
             dict(name="Movie (2023)", size=int(1.5 * GB), seeders=10, leechers=0)]   # YTS 1080p x265: different file
    out = collapse_reuploads(items)
    assert len(out) == 3
    show = next(o for o in out if o["name"].startswith("Show"))
    assert show["seeders"] == 30 and show["copies"] == 2 and show["leechers"] == 9
