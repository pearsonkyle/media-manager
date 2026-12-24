"""Is a file really the video or subtitle its name says? Decided from its bytes, never from its name.

An allowlist: a file has to look like a known video container or subtitle format. Anything unrecognised fails, so a
renamed program, script, shortcut or archive can't pass by being obscure. (Magika and libmagic were tried: both
misread many genuine AVI, MP4 and VobSub files, and libmagic calls PowerShell scripts plain text.)"""
import re
from pathlib import Path

HEAD = 64 * 1024
MP4_BOXES = {b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide", b"pnot"}
SUBTITLE = {
    ".srt": r"\d+:\d\d:\d\d\s*[,.:]\s*\d+\s*-->",
    ".vtt": r"\A\s*WEBVTT",
    ".ass": r"^\s*\[(Script Info|V4\+? Styles|Events)\]",
    ".ssa": r"^\s*\[(Script Info|V4\+? Styles|Events)\]",
    ".smi": r"\A\s*<SAMI",
    ".idx": r"\A\s*# VobSub index file",
    # MicroDVD, SubViewer, MPL2, or SubRip under another name
    ".sub": r"^\s*\{\d+\}\{\d*\}|\d+:\d\d:\d\d[.,:]\d+\s*(,|-->)\s*\d+:\d\d:\d\d|^\s*\[\d+\]\[\d*\]",
}
SUBTITLE = {k: re.compile(v, re.I | re.M) for k, v in SUBTITLE.items()}
KNOWN_BAD = [(b"MZ", "a Windows program"), (b"\x7fELF", "a Linux program"), (b"#!", "a script"),
             (b"L\0\0\0\x01\x14\x02\0", "a Windows shortcut"), (b"PK\x03\x04", "a ZIP archive"),
             (b"Rar!", "a RAR archive"), (b"7z\xbc\xaf", "a 7z archive"), (b"%PDF", "a PDF")]


def is_video(b: bytes):
    if b[:4] == b"\x1aE\xdf\xa3":                                   # Matroska, WebM
        return True
    if b[4:8] in MP4_BOXES:                                         # MP4, M4V, MOV
        return True
    if b[:4] == b"RIFF" and b[8:12] == b"AVI ":
        return True
    if b[:4] in (b"\0\0\x01\xba", b"\0\0\x01\xb3"):                 # MPEG program / video stream, VOB, VobSub
        return True
    if b[:8] == b"\x30\x26\xb2\x75\x8e\x66\xcf\x11":                # WMV
        return True
    if b[:4] == b"FLV\x01" or (b[:4] == b"OggS" and b"video" in b[:512]):
        return True
    # transport stream: a sync byte at every packet (M2TS puts 4 bytes in front of each)
    return any(len(b) > at + 5 * n and all(b[at + i * n] == 0x47 for i in range(5)) for at, n in ((0, 188), (4, 192)))


def _text(b: bytes):
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16", "replace")
    if b.count(0) > len(b) // 20:                   # real subtitles can have a stray NUL after each line
        return None
    return b.replace(b"\0", b"").decode("utf-8-sig", "replace")


def problem(p: Path, subtitle: bool):
    """None if the contents fit the kind of file its name says, else what's wrong."""
    try:
        with open(p, "rb") as f:
            b = f.read(HEAD)
    except OSError as e:
        return f"can't be read ({e.strerror})"
    for magic, what in KNOWN_BAD:
        if b.startswith(magic):
            return f"is really {what}"
    if not subtitle:
        return None if is_video(b) else "doesn't contain video"
    ext = p.suffix.lower()
    if ext == ".sup":
        return None if b[:2] == b"PG" else "doesn't contain subtitles"
    if ext == ".sub" and b[:4] == b"\0\0\x01\xba":
        return None
    t = _text(b)
    return None if t and ext in SUBTITLE and SUBTITLE[ext].search(t) else "doesn't contain subtitles"
