"""Automatic "upgrade and delete the old copy": only when it is clearly safe."""
from pathlib import Path

import pytest

from app import filing, pipeline


def comparison(tmp_path, new=(1, 4, 1, 0, 0), old=(1, 3, 1, 0, 0), new_min=45, old_min=45,
               file="Show (2020) - S01E02 - Name.mkv", episode=2):
    return dict(src=str(tmp_path / "dl" / "new.mkv"), file=str(tmp_path / file), season=1, episode=episode,
                new=dict(exists=True, quality=list(new), duration_min=new_min),
                old=dict(exists=True, quality=list(old), duration_min=old_min))


def plan(eps=(2,)):
    p = filing.Plan()
    p.info["episodes"] = [dict(season=1, episodes=list(eps))]
    return p


def test_higher_resolution_same_episode_is_replaceable(tmp_path):
    assert pipeline.why_not_replace(plan(), [comparison(tmp_path)]) == ""


@pytest.mark.parametrize("kw", [
    dict(new=(1, 3, 1, 9e9, 9e9)),                   # same resolution, only a bigger file
    dict(new=(1, 2, 1, 0, 0)),                       # lower resolution
    dict(old=(1, 0, 0, 0, 0)),                       # old one couldn't be measured
    dict(new=(0, 5, 1, 0, 0)),                       # CAM/TS
    dict(new_min=20),                                # much shorter: sample or wrong video
    dict(new_min=None),
    dict(file="Show (2020) - S01E02 Extended.mkv"),  # a special edition
    dict(file="Show (2020) - S01E02-E03 - Name.mkv"),  # old file also holds E03
])
def test_anything_doubtful_keeps_the_old_copy(tmp_path, kw):
    assert pipeline.why_not_replace(plan(), [comparison(tmp_path, **kw)]) != ""


def test_one_doubtful_copy_keeps_them_all(tmp_path):
    good = comparison(tmp_path)
    bad = comparison(tmp_path, new=(1, 3, 1, 0, 0))
    assert pipeline.why_not_replace(plan(), [good, bad]) != ""


def test_replace_adds_the_delete_only_when_safe(tmp_path, monkeypatch):
    c = comparison(tmp_path)
    monkeypatch.setattr(pipeline, "compare", lambda doc: [c])
    p = plan()
    p.info["duplicates"] = [dict(file=c["file"], src=c["src"])]
    p.block("your library already has S01E02: x.mkv")
    ok, note = pipeline.replace_lower(p, "tv", {})
    assert ok == [c["file"]] and note == "" and p.blockers == []
    assert [r["action"] for r in p.rows] == ["delete_dupe"]


def test_replace_does_nothing_if_something_else_blocks(tmp_path, monkeypatch):
    c = comparison(tmp_path)
    monkeypatch.setattr(pipeline, "compare", lambda doc: [c])
    p = plan()
    p.info["duplicates"] = [dict(file=c["file"], src=c["src"])]
    p.block("identity not confirmed")
    ok, _ = pipeline.replace_lower(p, "tv", {})
    assert ok == [] and p.blockers == ["identity not confirmed"]


MKV = b"\x1aE\xdf\xa3"


def test_end_to_end_on_temporary_files(tmp_path, monkeypatch):
    """Real plan + apply: the old copy (same file name as the new one) goes, the neighbour stays."""
    tv, dl = tmp_path / "TV Shows", tmp_path / "TV Shows" / "Show.S01E02.1080p"
    show = tv / "Show (2020)"
    old = show / "Season 01" / "Show (2020) - S01E02 - Two.mkv"
    other = show / "Season 01" / "Show (2020) - S01E03 - Three.mkv"
    new = dl / "Show.S01E02.1080p.mkv"
    for f, data in ((old, MKV + b"old"), (other, MKV + b"other"), (new, MKV + b"new-and-better")):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    p = filing.plan_tv(dl, show, {(1, 2): "Two", (1, 3): "Three"},
                       lambda s, e: [dict(file=str(old), size=3)] if e == 2 else [])
    assert p.blockers
    c = comparison(tmp_path)
    c.update(src=str(new), file=str(old))
    monkeypatch.setattr(pipeline, "compare", lambda doc: [c])
    ok, why = pipeline.replace_lower(p, "tv", {})
    assert ok == [str(old)] and why == "" and p.blockers == []
    filing.apply_rows(p.rows, dl, [tv], tmp_path / "journal.jsonl", replace_ok=ok)
    assert old.read_bytes() == MKV + b"new-and-better"
    assert other.read_bytes() == MKV + b"other"
    assert not new.exists() and not list(show.rglob("*.replaced-by-dashboard"))
