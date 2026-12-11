"""Fixes to ~/Programs/misc/media-organizer/organize.py, exercised on a temp library (never the real drive).
Plex, qBittorrent and TVmaze are stubbed; the organizer's out/ dir is redirected to tmp."""
import json
from pathlib import Path

import pytest

from app import config  # noqa: F401  (organizer on sys.path)
import organize as O

REAL_TVMAZE, REAL_QBIT = O.tvmaze_episodes, O.qbit_busy


def mk(root: Path, rel: str, size=1000):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\0" * size)
    return p


@pytest.fixture
def org(tmp_path, monkeypatch):
    root = tmp_path / "media"
    movies, tv, out = root / "Movies", root / "TV Shows", tmp_path / "out"
    for d in (movies, tv, out):
        d.mkdir(parents=True)
    for k, v in dict(ROOT=root, MOVIES=movies, TV=tv, OUT=out, OVERRIDES=tmp_path / "overrides.json").items():
        monkeypatch.setattr(O, k, v)
    monkeypatch.setattr(O, "plex_snapshot", lambda: {})
    monkeypatch.setattr(O, "qbit_busy", lambda: [])
    eps = {}
    monkeypatch.setattr(O, "tvmaze_episodes", lambda show: eps.get(show, []))
    monkeypatch.setattr(O, "probe", lambda p: (1_320_000, 640, 480, "h264", 1_000_000))
    O._tvm.clear()
    return dict(root=root, movies=movies, tv=tv, out=out, eps=eps)


def plan_rows(org):
    plan, items, fs = O.build_plan()
    return plan, {Path(r[1]).name: r for r in plan.rows}


def test_year_seasons_parse():
    show = Path("/x/Looney Tunes (1929)")
    r = O.parse_episode(show / "Season 1930" / "Looney Tunes (1929) - S1930E02 - Congo Jazz.mkv", show)
    assert r[0] == 1930 and r[1] == [2]
    r = O.parse_episode(show / "Season 1930" / "E05 - Something.mkv", show)
    assert r[0] == 1930 and r[1] == [5]
    assert O.season_from_dirs(("Season 02",)) == 2
    assert O.season_from_dirs(("2008",)) is None, "a bare year folder is not a season"


def test_disk_only_show_keeps_its_title_year_folder(org):
    for top in ("Star Trek - The Next Generation (1987)", "The Wire (2002)", "Looney Tunes (1929)"):
        mk(org["tv"], f"{top}/Season 01/{top} - S01E01 - Pilot.mkv")
    mk(org["tv"], "Looney Tunes (1929)/Season 1930/Looney Tunes (1929) - S1930E02 - Congo Jazz.mkv")
    plan, items, fs = O.build_plan()
    assert fs["Star Trek - The Next Generation (1987)"] == "Star Trek - The Next Generation (1987)"
    assert fs["The Wire (2002)"] == "The Wire (2002)"
    assert not [r for r in plan.rows if r[0] == "move"], plan.rows


def test_specials_go_to_season_00(org):
    mk(org["tv"], "Futurama (1999)/Specials/Futurama (1999) - S00E01 - Bender's Big Score.mkv")
    plan, rows = plan_rows(org)
    r = rows["Futurama (1999) - S00E01 - Bender's Big Score.mkv"]
    assert r[0] == "move" and "/Season 00/" in r[2]


def test_extras_go_to_plex_folder_names(org):
    mk(org["tv"], "Dexter (2006)/Season 01/Dexter (2006) - S01E01 - Dexter.mkv")
    mk(org["tv"], "Dexter (2006)/Extras/Dexter Featurette - Blood.mkv")
    mk(org["tv"], "Dexter (2006)/Extras/Season 1 Trailer.mkv")
    mk(org["tv"], "Dexter (2006)/Extras/Cast Party.mkv")
    plan, rows = plan_rows(org)
    assert rows["Dexter Featurette - Blood.mkv"][2].endswith("Dexter (2006)/Featurettes/Dexter Featurette - Blood.mkv")
    assert rows["Season 1 Trailer.mkv"][2].endswith("Dexter (2006)/Trailers/Season 1 Trailer.mkv")
    assert rows["Cast Party.mkv"][2].endswith("Dexter (2006)/Other/Cast Party.mkv")


def test_file_in_plex_scenes_folder_is_an_extra_not_a_duplicate(org):
    show = "The Ren & Stimpy Show (1991)"
    mk(org["tv"], f"{show}/Season 01/{show} - S01E00 - Big House Blues (Nick Version).mkv")
    mk(org["tv"], f"{show}/Scenes/1e00-Big House Blues (Unedited Pilot).mkv", 2000)
    plan, rows = plan_rows(org)
    assert not any(r[0] == "delete_dupe" for r in plan.rows), plan.rows
    assert "1e00-Big House Blues (Unedited Pilot).mkv" not in rows, "already in a Plex extras folder: left alone"


def test_different_versions_are_never_deleted_as_duplicates(org):
    show = "Some Show (2000)"
    mk(org["tv"], f"{show}/Season 01/{show} - S01E01 - Pilot (Broadcast Version).mkv")
    mk(org["tv"], f"{show}/Season 01/old/{show} - S01E01 - Pilot (Unedited).mkv", 3000)
    plan, rows = plan_rows(org)
    assert not any(r[0] == "delete_dupe" for r in plan.rows)
    assert any("different versions" in why for _p, why in plan.review)


def test_tvmaze_cache_does_not_keep_failures(org, monkeypatch):
    import urllib.request
    real = REAL_TVMAZE
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise OSError("network down")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    assert real("Nonexistent Show (2001)") == []
    assert not (org["out"] / "tvmaze" / "nonexistentshow2001.json").exists(), "a failure is not cached"
    O._tvm.clear()
    real("Nonexistent Show (2001)")
    assert len(calls) == 2, "retried on the next run"


def test_tvmaze_cache_expires(org, monkeypatch):
    import time, urllib.request
    cache = org["out"] / "tvmaze" / (O.norm("Old Show (1990)") + ".json")
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps({"ts": time.time() - 30 * 86400, "eps": [{"season": 1, "number": 1, "name": "A"}]}))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    assert REAL_TVMAZE("Old Show (1990)") == [{"season": 1, "number": 1, "name": "A"}], \
        "a failed refresh falls back to the stale copy"


def _journal(org, entries):
    with open(org["out"] / "journal.jsonl", "a") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")


def test_undo_case_only_rename(org):
    d = org["movies"] / "Film (2000)"
    new = mk(d, "Film (2000).mkv")
    _journal(org, [{"action": "apply_start", "src": "", "dst": ""},
                   {"action": "move", "src": str(d / "film (2000).mkv"), "dst": str(new)}])
    O.undo()
    assert [p.name for p in d.iterdir()] == ["film (2000).mkv"]
    assert not (org["out"] / "journal.jsonl").exists()
    assert list(org["out"].glob("journal.undone-*.jsonl"))


def test_undo_last_only_reverses_the_latest_run(org):
    a1 = mk(org["movies"], "A (2001)/A (2001).mkv")
    b1 = mk(org["movies"], "B (2002)/B (2002).mkv")
    _journal(org, [{"action": "apply_start", "src": "", "dst": ""},
                   {"action": "move", "src": str(org["movies"] / "a.mkv"), "dst": str(a1)},
                   {"action": "apply_start", "src": "", "dst": ""},
                   {"action": "move", "src": str(org["movies"] / "b.mkv"), "dst": str(b1)}])
    O.undo(last=True)
    assert a1.exists() and (org["movies"] / "b.mkv").exists() and not b1.exists()
    left = [json.loads(l) for l in open(org["out"] / "journal.jsonl")]
    assert [j["action"] for j in left] == ["apply_start", "move"], "the earlier run stays undoable"


def test_report_warns_when_qbittorrent_is_unreachable(org, monkeypatch):
    import urllib.request
    monkeypatch.setattr(O, "qbit_busy", REAL_QBIT)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("refused")))
    O.QBIT_UNREACHABLE.clear()
    assert O.qbit_busy() == []
    plan, items, fs = O.build_plan()
    O.write_plan(plan, items, fs)
    assert "active downloads were NOT excluded" in (org["out"] / "report.md").read_text()
    O.QBIT_UNREACHABLE.clear()
