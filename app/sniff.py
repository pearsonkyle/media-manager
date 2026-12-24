"""Is a file really the video or subtitle its name says? Decided from its bytes, never from its name.

An allowlist: a file has to look like a known video container or subtitle format. Anything unrecognised fails, so a
renamed program, script, shortcut or archive can't pass by being obscure. (Magika and libmagic were tried: both
misread many genuine AVI, MP4 and VobSub files, and libmagic calls PowerShell scripts plain text.)"""
import functools, os, re
from pathlib import Path

from . import embedded

HEAD = 64 * 1024
MP4_BOXES = {b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide", b"pnot"}
SUBTITLE = {
    ".srt": r"\A\s*(\d+\s*\n\s*)?\d+:\d\d:\d\d\s*[,.:]\s*-?\d+\s*-->",     # from the first line: no script above it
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


# Subtitles may carry <i>, <b>, <font>. Some players render them as web pages, so nothing that runs or loads.
ACTIVE = re.compile(r"<\s*(script|iframe|object|embed|img|svg|link|meta|style)\b|<[^>]*\bon\w+\s*=|(java|vb)script:", re.I)
# Windows Media can open web pages while it plays, or ask for a "licence" from a web page
ASF = b"\x30\x26\xb2\x75\x8e\x66\xcf\x11"
ASF_BAD = [(bytes.fromhex("301afb1e620bd011a39b00a0c90348f6"), "has commands that can open web pages"),
           (bytes.fromhex("fbb3112223bdd211b4b700a0c955fc6e"), "is locked with DRM"),
           (bytes.fromhex("14e68a292226174cb935dae07ee9289c"), "is locked with DRM"),
           (bytes.fromhex("338505438169e6499b74ad12cb86d58c"), "is locked with DRM")]
# Matroska can carry attached files. Fonts and cover art are normal, these are not
PROGRAM = re.compile(rb"[\x20-\x7e\x80-\xff]+\.(exe|scr|com|bat|cmd|ps1|vbs|vbe|js|jse|wsf|hta|lnk|msi|dll|jar|sh|py|url|iso|zip"
                     rb"|rar|7z)\s*", re.I)


def _mkv_attached_program(b):
    """Name of an attached program or archive. A FileName element is 46 6E, a length (1 or 2 bytes), the name."""
    for m in re.finditer(rb"\x46\x6e([\x81-\xff]|[\x40-\x7f][\x00-\xff])", b):
        n = int.from_bytes(m[1], "big") & (0x7f if len(m[1]) == 1 else 0x3fff)
        name = b[m.end():m.end() + n].rstrip(b"\0")
        if n <= 1024 and PROGRAM.fullmatch(name):
            return name.decode("utf-8", "replace")
    return None


def _mp4_starts_ok(f, b, size):
    """The first box has a plausible size and is followed by another box. (Text such as "rem skip" is not.)"""
    n = int.from_bytes(b[:4], "big")
    if n == 1:
        n = int.from_bytes(b[8:16], "big")
    elif n == 0:
        n = size
    if not 8 <= n <= size:
        return False
    f.seek(n)
    nxt = f.read(8)
    return not nxt or (len(nxt) == 8 and nxt[4:].isalnum())


def _hidden(f, b, size):
    """Something in a genuine container that has no business in a film."""
    if b[:8] == ASF:
        f.seek(0)
        head = f.read(min(int.from_bytes(b[16:24], "little"), 8 * 2**20))
        return next((why for guid, why in ASF_BAD if guid in head), None)
    if b[:4] == b"\x1aE\xdf\xa3":
        for at in {0, max(0, size - 2**20)}:            # attachments sit before or after the film itself
            f.seek(at)
            name = _mkv_attached_program(f.read(2**20))
            if name:
                return f"has a program or archive attached ({name})"
    return None


def is_video(b: bytes):
    if b[:4] == b"\x1aE\xdf\xa3":                                   # Matroska, WebM
        return True
    if b[4:8] in MP4_BOXES:                                         # MP4, M4V, MOV
        return True
    if b[:4] == b"RIFF" and b[8:12] == b"AVI ":
        return True
    if b[:4] in (b"\0\0\x01\xba", b"\0\0\x01\xb3"):                 # MPEG program / video stream, VOB, VobSub
        return True
    if b[:8] == ASF:                                                # WMV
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


@functools.lru_cache(4096)
def _embedded(path, size, mtime_ns):
    """The whole file is read (about a minute for a 7 GB film on a hard drive), so once per version of a file."""
    return embedded.find(path, 1)


def problem(p: Path, subtitle: bool):
    """None if the contents fit the kind of file its name says, else what's wrong."""
    try:
        with open(p, "rb") as f:
            b = f.read(HEAD)
            st = os.fstat(f.fileno())
            size = st.st_size
            text = b + f.read(16 * 2**20) if subtitle else b""
            boxes_ok = b[4:8] not in MP4_BOXES or _mp4_starts_ok(f, b, size)
            hidden = None if subtitle else _hidden(f, b, size)
    except OSError as e:
        return f"can't be read ({e.strerror})"
    for magic, what in KNOWN_BAD:
        if b.startswith(magic):
            return f"is really {what}"
    if not subtitle and not (is_video(b) and boxes_ok):
        return "doesn't contain video"
    if hidden:
        return hidden
    try:
        inside = _embedded(str(p), size, st.st_mtime_ns)
    except OSError as e:
        return f"can't be read ({e.strerror})"
    if inside:
        return f"has a {inside[0][1]} hidden inside, at byte {inside[0][0]:,}"
    if not subtitle:
        return None
    ext = p.suffix.lower()
    if ext == ".sup":
        return None if b[:2] == b"PG" else "doesn't contain subtitles"
    if ext == ".sub" and b[:4] == b"\0\0\x01\xba":
        return None
    t = _text(b)
    if t and ACTIVE.search(_text(text) or t):
        return "contains web page code"
    return None if t and ext in SUBTITLE and SUBTITLE[ext].search(t) else "doesn't contain subtitles"
