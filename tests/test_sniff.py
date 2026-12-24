"""Contents decide, not names."""
import pytest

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
