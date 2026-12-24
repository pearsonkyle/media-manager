"""Contents decide, not names."""
import pytest

from app.filing import SUB_EXT
from app.checker import formats
from app.sniff import problem

PS1 = b"$c = New-Object System.Net.WebClient\nStart-Process calc\n"
SRT = b"1\r\n00:00:01,000 --> 00:00:02,000\r\nHi\r\n"
TS = (b"\x47" + b"\1" * 187) * 6


@pytest.mark.parametrize("name,data", [
    ("a.mkv", b"MZ\x90\0"), ("a.srt", b"MZ\x90\0"), ("a.mp4", b"\x7fELF\2"), ("a.mkv", b"PK\3\4"), ("a.avi", b"RIFF\0\0\0\0WAVE"),
    ("a.mkv", b"L\0\0\0\x01\x14\x02\0"), ("a.mp4", b"\0" * 5000), ("a.mkv", b""), ("a.mkv", SRT), ("a.ts", b"\x47" * 9),
    ("a.srt", PS1), ("a.srt", b"@echo off\r\ncalc\r\n"), ("a.srt", b"#!/bin/sh\nrm x --> y"), ("a.srt", b""),
    ("a.srt", b"<html><script>alert(1)</script>"), ("a.ass", SRT), ("a.idx", PS1), ("a.sub", PS1)])
def test_fakes(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    assert problem(p, name[-3:] in ("srt", "ass", "idx", "sub"))


ASF = bytes.fromhex("3026b2758e66cf11a6d900aa0062ce6c") + (300).to_bytes(8, "little") + b"\0" * 6
PE = b"MZ" + b"\0" * 58 + (64).to_bytes(4, "little") + b"PE\0\0\x64\x86\3\0" + b"\0" * 12 + b"\xf0\0" + b"\0" * 300
ZIP = b"PK\3\4\x14\0\0\0\x08\0" + b"\0" * 16 + b"\5\0\0\0a.exe" + b"x" * 50
MKV = b"\x1aE\xdf\xa3" + b"\0" * 99


@pytest.mark.parametrize("name,data,why", [
    ("a.mp4", b"rem skip\r\n@calc.exe\r\n", "video"), ("a.mkv", b"set free=1\npowershell calc", "video"),
    ("a.wmv", ASF + bytes.fromhex("301afb1e620bd011a39b00a0c90348f6"), "web pages"),
    ("a.wmv", ASF + bytes.fromhex("fbb3112223bdd211b4b700a0c955fc6e"), "DRM"),
    ("a.mkv", MKV + b"\x46\x6e\x89setup.exe\x46\x60", "setup.exe"),
    ("a.mkv", MKV + b"\0" * 3 * 2**20 + b"\x46\x6e\x89setup.exe\x46\x60", "setup.exe"),
    ("a.mkv", MKV + b"\7" * 3 * 2**20 + PE + b"\7" * 3 * 2**20, "Windows program hidden"), ("a.avi", b"RIFF\0\0\0\1AVI LIST" + PE, "Windows"),
    ("a.mp4", b"\0\0\0\x10ftypisom\0\0\2\0" + b"\0\0\0\0mdat" + b"\7" * 9**6 + ZIP, "ZIP"),
    ("a.srt", SRT * 3000 + b"<script>x()</script>", "web page"), ("a.srt", SRT + b"<script>x()</script>", "web page"), ("a.srt", SRT + b"<b onclick=x>", "web page"),
    ("a.srt", b"@echo off\r\nrem 0:00:01,0 --> x\r\n", "subtitles")])
def test_tricky_fakes(tmp_path, name, data, why):
    p = tmp_path / name
    p.write_bytes(data)
    assert why in (problem(p, name.endswith("srt")) or "accepted")


@pytest.mark.parametrize("name,data", [
    ("a.wmv", ASF), ("a.mkv", MKV + b"MZ PK\3\4 Rar! \x7fELF" * 999), ("a.mkv", MKV + b"\x46\x6e\x89arial.ttf\x46\x60"), ("a.srt", SRT + b"<i>Hi</i> <font color=red>x</font>"),
    ("a.mkv", b"\x1aE\xdf\xa3"), ("a.mp4", b"\0\0\0\x10ftypisom\0\0\2\0" + b"\0\0\0\0mdat"), ("a.avi", b"RIFF\1\2\3\4AVI LIST"), ("a.vob", b"\0\0\1\xba"),
    ("a.ts", TS), ("a.m2ts", (b"\0\0\0\0\x47" + b"\1" * 187) * 6), ("a.srt", SRT), ("a.srt", b"\xef\xbb\xbf" + SRT),
    ("a.srt", SRT.decode().encode("utf-16")), ("a.srt", SRT + b"\0\r\n"), ("a.srt", SRT.replace(b"Hi", b"Caf\xe9")),
    ("a.vtt", b"WEBVTT\n"), ("a.ass", b"\xef\xbb\xbf[Script Info]\n"), ("a.sub", b"{1}{20}Hi"), ("a.sub", b"\0\0\1\xba"),
    ("a.idx", b"# VobSub index file, v7"), ("a.sup", b"PG\0")])
def test_genuine(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    assert problem(p, name[-3:] in ("srt", "vtt", "ass", "idx", "sub", "sup")) is None


STUB = b"This program cannot be run in DOS mode"
SEG = b"\x1aE\xdf\xa3\x80\x18S\x80g"                  # a well-formed Matroska: header, then one segment


def mkv(body, tail=b""):
    return SEG + (len(body) | 1 << 56).to_bytes(8, "big") + body + tail


@pytest.mark.parametrize("name,data,why", [
    ("a.mkv", mkv(b"\7" * 9000 + bytes(c ^ 0x5a for c in STUB) + b"\7" * 9000), "scrambled Windows program"),
    ("a.mkv", mkv(b"\7" * 9000 + b"TVqQAAMAAAAEAAAA"), "base64"), ("a.mkv", mkv(b"\7" * 99 + b"\xca\xfe\xba\xbe\0\0\0\x34" + b"\7" * 99), "Java"),
    ("a.mkv", mkv(b"\7" * 9000, b"\x99" * 5000), "unexplained data"),
    ("a.mp4", b"\0\0\0\x10ftypisom\0\0\2\0" + b"\0\0\0\x10mdat" + b"\7" * 8 + b"\x99" * 5000, "unexplained data"),
    ("a.avi", b"RIFF\4\0\0\0AVI " + b"\x99" * 5000, "unexplained data"),
    ("a.mkv", mkv(b"\7" * 3 * 2**20 + b"\x61\xa7\x41\x00\x46\x6e\x89setup.exe" + b"\7" * 3 * 2**20), "attached"),
    ("a.srt", SRT + b"\r\n" + b"$x = Get-Thing 'long enough'\r\n" * 20, "isn't subtitles")])
def test_hidden_payloads(tmp_path, name, data, why):
    p = tmp_path / name
    p.write_bytes(data)
    assert why in (problem(p, name.endswith("srt")) or "accepted")


@pytest.mark.parametrize("name,data", [
    ("a.mkv", mkv(b"\7" * 9000)), ("a.mkv", mkv(b"\7" * 9000, b"\x99" * 600)), ("a.mkv", mkv(b"\7" * 9000, b"\0" * 9000)),
    ("a.mkv", mkv(b"\7" * 9000 + STUB)), ("a.mkv", mkv(b"\7" * 9 + b"\x61\xa7\x41\x00\x46\x6e\x89arial.ttf" + b"\7" * 9000)),
    ("a.srt", b"".join(SRT.replace(b"Hi", b"One\r\nTwo\r\nThree\r\n") for _ in range(50)))])
def test_no_false_alarms(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    assert problem(p, name.endswith("srt")) is None


def test_site_gives_the_same_answers(tmp_path):
    """The "Check a file" page is a JavaScript copy of these rules: same words for every case in this file."""
    import json, shutil, subprocess
    from pathlib import Path
    node = shutil.which("node")
    if not node or int(subprocess.run([node, "-p", "process.versions.node"], capture_output=True, text=True).stdout.split(".")[0]) < 20:
        pytest.skip("needs Node 20+")
    cases = []
    for f in (test_fakes, test_tricky_fakes, test_genuine, test_hidden_payloads, test_no_false_alarms):
        for name, data, *_ in f.pytestmark[0].args[1]:
            p = tmp_path / str(len(cases)) / name
            p.parent.mkdir()
            p.write_bytes(data)
            cases.append([str(p), p.suffix, formats.problem(p, p.suffix in SUB_EXT)])
    js = (Path(__file__).parent.parent / "frontend/src/check/magika_safety.mjs").as_uri()
    code = f"""import {{ openAsBlob, readFileSync }} from "node:fs"; import {{ problem }} from "{js}";
      const out = []; for (const [p, ext] of JSON.parse(readFileSync(0))) out.push(await problem(await openAsBlob(p), ext)); console.log(JSON.stringify(out));"""
    r = subprocess.run([node, "--input-type=module", "-e", code], input=json.dumps(cases), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout.strip().splitlines()[-1])
    assert [(c[0][-9:], g) for c, g in zip(cases, got)] == [(c[0][-9:], c[2]) for c in cases]
