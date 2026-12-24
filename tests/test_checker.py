"""The copied checker is the pinned one, and its malware signs reach both the filing step and the website."""
import hashlib, json, shutil, subprocess
from pathlib import Path

import pytest

from app.checker.suspect import suspect
from app.sniff import problem

ROOT = Path(__file__).parent.parent
SRT = "1\n00:00:01,000 --> 00:00:02,000\nHi\n"


def test_files_match_the_lock():
    lock = json.loads((ROOT / "checker.lock.json").read_text())
    for name, f in lock["files"].items():
        assert hashlib.sha256((ROOT / f["path"]).read_bytes()).hexdigest() == f["installed"], f"{f['path']} was edited by hand: change {name} in {lock['repo']}"


def test_suspected_malware_is_refused(tmp_path):
    for name, text, why in (("film.srt.exe", "MZ", "pretends to be"), ("film\u202etrs.mkv", "x", "hidden characters"),
                            ("a.srt", SRT + "powershell -enc " + "QUJD" * 20, "encoded PowerShell")):
        (tmp_path / name).write_text(text)
        assert why in problem(tmp_path / name, name.endswith("srt"))
        assert problem(tmp_path / name, name.endswith("srt")).startswith("suspected malware")
    (tmp_path / "ok.srt").write_text(SRT + "\n2\n00:00:03,000 --> 00:00:04,000\nHe opened PowerShell and mined some bitcoin.\n")
    assert problem(tmp_path / "ok.srt", True) is None


SAMPLES = json.loads((ROOT / "tests/checker_samples.json").read_text())         # inert one-liners, none of which works
CASES = [(level, id, *SAMPLES[level][id]) for level in ("suspected", "caution", "no signs") for id in SAMPLES[level]]


@pytest.mark.parametrize("level,id,name,text", CASES, ids=[c[1] for c in CASES])
def test_signs(tmp_path, level, id, name, text):
    (tmp_path / name).write_text(text)
    assert suspect(tmp_path / name).level == level


def test_site_finds_the_same_signs():
    node = shutil.which("node")
    if not node or int(subprocess.run([node, "-p", "process.versions.node"], capture_output=True, text=True).stdout.split(".")[0]) < 20:
        pytest.skip("needs Node 20+")
    code = f"""import {{ readFileSync }} from "node:fs"; import {{ suspectText }} from "{(ROOT / "frontend/src/check/suspect.mjs").as_uri()}";
      console.log(JSON.stringify(JSON.parse(readFileSync(0)).map(([, , name, text]) => suspectText(text, name).level)));"""
    r = subprocess.run([node, "--input-type=module", "-e", code], input=json.dumps(CASES), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == [c[0] for c in CASES]
