"""Organizer 'Needs a decision' deletions: only listed files inside Movies/TV, never active downloads or planned moves."""
import asyncio

import pytest

from app import organizer, qbit, store
from app.config import CFG


@pytest.fixture
def lib(tmp_path, monkeypatch):
    media = tmp_path / "media"
    movies, tv = media / "Movies", media / "TV Shows"
    for d in (movies, tv):
        d.mkdir(parents=True)
    out = tmp_path / "out"
    out.mkdir()
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "dashboard.db")
    store._local.c = None
    monkeypatch.setattr(organizer, "OUT", out)
    monkeypatch.setattr(organizer, "DECISIONS_LOG", tmp_path / "decisions.jsonl")
    monkeypatch.setitem(CFG["paths"], "media_root", str(media))
    monkeypatch.setitem(CFG["paths"], "movies", str(movies))
    monkeypatch.setitem(CFG["paths"], "tv", str(tv))
    listed = []

    async def torrents(**_):
        return listed
    monkeypatch.setattr(qbit, "torrents", torrents)

    def write(files, report_paths, plan_srcs=()):
        for rel in files:
            p = media / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x" * 10)
        (out / "report.md").write_text("# plan\n\n## Needs a decision (n)\n" +
                                       "".join(f"- `{r}` - subtitle: couldn't tell which video it belongs to\n"
                                               for r in report_paths))
        (out / "plan.tsv").write_text("action\tsrc\tdst\tnote\n" +
                                      "".join(f"move\t{media / s}\t{media / s}.x\t\n" for s in plan_srcs))
    yield dict(media=media, write=write, listed=listed)
    store._local.c = None


def test_delete_only_safe_listed_files(lib):
    m = lib["media"]
    lib["write"](["Movies/Old (1990)/Subs/a.srt", "Movies/Keep (2000)/b.srt", "Movies/Moving (2001)/c.srt",
                  "TV Shows/Busy/d.srt", "Games/e.srt"],
                 ["Movies/Old (1990)/Subs/a.srt", "Movies/Moving (2001)/c.srt", "TV Shows/Busy/d.srt", "Games/e.srt",
                  "Movies/../../etc/passwd"],
                 plan_srcs=["Movies/Moving (2001)/c.srt"])
    lib["listed"].append(dict(content_path=str(m / "TV Shows/Busy")))
    res = asyncio.run(organizer.delete_files(["Movies/Old (1990)/Subs/a.srt", "Movies/Keep (2000)/b.srt",
                                              "Movies/Moving (2001)/c.srt", "TV Shows/Busy/d.srt", "Games/e.srt",
                                              "Movies/../../etc/passwd"]))
    assert [d["path"] for d in res["deleted"]] == ["Movies/Old (1990)/Subs/a.srt"]
    why = {r["path"]: r["why"] for r in res["refused"]}
    assert "not in the current" in why["Movies/Keep (2000)/b.srt"]
    assert "plan moves" in why["Movies/Moving (2001)/c.srt"]
    assert "still active" in why["TV Shows/Busy/d.srt"]
    assert "outside" in why["Games/e.srt"] and "outside" in why["Movies/../../etc/passwd"]
    assert not (m / "Movies/Old (1990)").exists(), "emptied folders are pruned"
    assert (m / "Movies").is_dir() and (m / "Movies/Keep (2000)/b.srt").exists()


def test_refuses_everything_when_qbittorrent_is_down(lib, monkeypatch):
    lib["write"](["Movies/Old (1990)/a.srt"], ["Movies/Old (1990)/a.srt"])

    async def down(**_):
        raise qbit.QbitError("connection refused")
    monkeypatch.setattr(qbit, "torrents", down)
    with pytest.raises(RuntimeError):
        asyncio.run(organizer.delete_files(["Movies/Old (1990)/a.srt"]))
    assert (lib["media"] / "Movies/Old (1990)/a.srt").exists()
