"""Real little videos through the real sandbox (skipped where bubblewrap isn't available, like GitHub's runners)."""
import pytest

from app import pipeline, playtest
from app.filing import Plan

real_problem = playtest.problem             # before conftest.py replaces it


def make(path, seconds=120):
    import av
    from PIL import Image
    with av.open(str(path), "w") as c:
        s = c.add_stream("mpeg4", rate=5)
        s.codec_context.width, s.codec_context.height, s.codec_context.pix_fmt = 160, 120, "yuv420p"
        s.codec_context.gop_size = 10
        for i in range(seconds * 5):
            img = Image.effect_noise((160, 120), 90).convert("RGB")
            for p in s.encode(av.VideoFrame.from_image(img)):
                c.mux(p)
        for p in s.encode():
            c.mux(p)
    return path


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    if not playtest.available():
        pytest.skip("no sandbox here")
    return make(tmp_path_factory.mktemp("v") / "good.mkv")


def test_plays(video):
    assert real_problem(video) is None


def test_damage_is_noticed(video, tmp_path):
    b = video.read_bytes()
    cut, junk = tmp_path / "cut.mkv", tmp_path / "junk.mkv"
    cut.write_bytes(b[:len(b) * 6 // 10])
    junk.write_bytes(b"\x1aE\xdf\xa3" + b"\7" * 9000)
    assert "the picture stops after 1 of 2 minutes" in real_problem(cut)
    assert "can't be opened" in real_problem(junk)


def test_sandbox_hides_everything_else(video, tmp_path):
    import subprocess
    (tmp_path / "secret").write_text("x")
    code = (f"import os,socket\nassert not os.path.exists({str(tmp_path / 'secret')!r})\n"
            "try: open('/in','ab'); raise SystemExit(3)\nexcept OSError: pass\n"
            "try: socket.create_connection(('1.1.1.1', 53), 2); raise SystemExit(4)\nexcept OSError: pass")
    assert subprocess.run(playtest._sandbox(video, code), timeout=30).returncode == 0


def test_no_sandbox_means_no_test(monkeypatch, tmp_path):
    monkeypatch.setattr(playtest, "available", lambda: False)
    monkeypatch.setattr(playtest.subprocess, "run", lambda *a, **k: pytest.fail("ran without a sandbox"))
    assert real_problem(tmp_path / "x.mkv") is None


def test_unplayable_video_blocks_filing(monkeypatch):
    monkeypatch.setattr(playtest, "problem", lambda p: "it has no picture" if p.name == "b.mkv" else None)
    plan = Plan()
    plan.add("move", "/d/a.mkv", "/m/a.mkv")
    plan.add("move", "/d/a.srt", "/m/a.srt")
    assert not pipeline.play_all(plan)
    plan.add("move", "/d/b.mkv", "/m/b.mkv")
    assert pipeline.play_all(plan) and plan.blockers == ["b.mkv may not play: it has no picture"]
    assert not any(pipeline.HARD.search(b) for b in plan.blockers), "you can still file it from Review"
