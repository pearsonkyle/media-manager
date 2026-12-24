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


@pytest.mark.parametrize("name,data", [
    ("a.mkv", b"\x1aE\xdf\xa3"), ("a.mp4", b"\0\0\0\x20ftypisom"), ("a.avi", b"RIFF\1\2\3\4AVI LIST"), ("a.vob", b"\0\0\1\xba"),
    ("a.ts", TS), ("a.m2ts", (b"\0\0\0\0\x47" + b"\1" * 187) * 6), ("a.srt", SRT), ("a.srt", b"\xef\xbb\xbf" + SRT),
    ("a.srt", SRT.decode().encode("utf-16")), ("a.srt", SRT + b"\0\r\n"), ("a.srt", SRT.replace(b"Hi", b"Caf\xe9")),
    ("a.vtt", b"WEBVTT\n"), ("a.ass", b"\xef\xbb\xbf[Script Info]\n"), ("a.sub", b"{1}{20}Hi"), ("a.sub", b"\0\0\1\xba"),
    ("a.idx", b"# VobSub index file, v7"), ("a.sup", b"PG\0")])
def test_genuine(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    assert problem(p, name[-3:] in ("srt", "vtt", "ass", "idx", "sub", "sup")) is None
