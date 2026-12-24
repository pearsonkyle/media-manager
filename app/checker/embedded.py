"""Find programs and archives hidden anywhere inside a file: glued on the front, stuck on the end, or attached in the
middle. Reads the whole file and checks each candidate's structure, not just its first bytes, so random video data
doesn't set it off. Also reports data left over after an MP4, MKV or AVI has ended, which catches payloads that are
encrypted and so look like nothing at all. Standard library only.

    python embedded.py FILE...        prints what it finds; exit status 1 if anything was found
"""
import mmap, re, struct, sys, zlib

MAGICS = [b"MZ", b"\x7fELF", b"PK\x03\x04", b"Rar!\x1a\x07", b"7z\xbc\xaf\x27\x1c", b"MSCF\0\0\0\0",
          b"L\0\0\0\x01\x14\x02\0\0\0\0\0\xc0\0\0\0\0\0\0\x46", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
          b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe",
          b"\xca\xfe\xba\xbe", b"dex\n0", b"\xfd7zXZ\0", b"\x01CD001\x01\0"]
# long enough that finding one is never chance
PLAIN = {b"TVqQAAMAAAAEAAAA": "Windows program (base64)", b"TVpQAAIAAAAEAA8A": "Windows program (base64)",
         b"\n@echo off\r\n": "Windows batch script", b"#!/bin/sh\n": "shell script", b"#!/bin/bash\n": "shell script",
         b"#!/usr/bin/env ": "script", b"powershell.exe -": "PowerShell command", b"WScript.CreateObject(": "Windows script",
         b"<HTA:APPLICATION": "HTML application", b"%PDF-1.": "PDF", b"1AY&SY": "bzip2 archive"}
# every Windows program carries one of these. XOR of neighbouring bytes is the same whatever single-byte key hid it
STUBS = [b"This program cannot be run in DOS mode", b"This program must be run under Win32"]
STUB_DIFFS = [bytes(a ^ b for a, b in zip(s, s[1:])) for s in STUBS]
ATTACHED = re.compile(rb"\x46\x6e([\x81-\xff]|[\x40-\x7f][\x00-\xff])")       # Matroska FileName: ID, length, then the name
PROGRAM = re.compile(rb"[\x20-\x7e\x80-\xff]+\.(exe|scr|com|bat|cmd|ps1|vbs|vbe|js|jse|wsf|hta|lnk|msi|dll|jar|sh|py|url|iso|zip"
                     rb"|rar|7z)\s*", re.I)
MP4 = {b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide", b"pnot", b"moof", b"mfra", b"sidx", b"ssix", b"styp", b"uuid",
       b"udta", b"meta", b"emsg", b"prft", b"pdin", b"junk", b"imda"}
SPARE = 4096                                    # genuine files can have a little padding after the end
CHUNK, OVERLAP = 8 * 2**20, 64
ZIP_METHODS = {0, 8, 9, 12, 14, 93, 95, 98, 99}


def _check(m, i, size):
    """What starts at offset i, or None if it only looks like something by chance."""
    b = m[i:i + 64]
    if b[:2] == b"MZ":
        if len(b) < 64:
            return None
        at = i + struct.unpack_from("<I", b, 60)[0]
        if not i + 64 <= at <= min(size - 24, i + 2**20) or m[at:at + 4] != b"PE\0\0":
            return None
        sections, opt = struct.unpack_from("<H", m, at + 6)[0], struct.unpack_from("<H", m, at + 20)[0]
        return "Windows program" if 1 <= sections <= 96 and opt in range(96, 1025) else None
    if b[:4] == b"\x7fELF":
        if len(b) < 24 or b[4] not in (1, 2) or b[5] not in (1, 2) or b[6] != 1 or b[9:16].strip(b"\0"):
            return None
        kind = struct.unpack_from("<H" if b[5] == 1 else ">H", b, 16)[0]
        return "Linux program" if 1 <= kind <= 4 else None
    if b[:4] == b"PK\3\4":
        if len(b) < 31:
            return None
        ver, _flags, method = struct.unpack_from("<HHH", b, 4)
        n, extra = struct.unpack_from("<HH", b, 26)
        name = m[i + 30:i + 30 + n]
        ok = (ver & 0xff) <= 63 and method in ZIP_METHODS and 1 <= n <= 512 and len(name) == n and extra < 4096
        return "ZIP archive" if ok and not re.search(rb"[\x00-\x1f\x7f]", name) else None
    if b[:4] == b"Rar!":
        return "RAR archive" if b[6:7] == b"\0" or b[6:8] == b"\1\0" else None
    if b[:2] == b"7z":
        return "7z archive" if len(b) >= 32 and b[6] == 0 else None
    if b[:4] == b"L\0\0\0":
        return "Windows shortcut"
    if b[:4] == b"\xd0\xcf\x11\xe0":
        return "Office or MSI file" if len(b) >= 32 and b[28:30] == b"\xfe\xff" and b[26:28] in (b"\3\0", b"\4\0") else None
    if b[:4] == b"MSCF":
        return "CAB archive" if len(b) >= 26 and b[24:26] == b"\3\1" else None
    if b[:4] == b"\xca\xfe\xba\xbe":
        a, c = struct.unpack_from(">II", b + b"\0" * 12, 4)
        if a <= 0xffff and 45 <= a <= 80:
            return "Java program"
        return "macOS program" if 1 <= a <= 10 and c & 0xffffff in (7, 12, 18) else None
    if b[:4] == b"dex\n":
        return "Android program" if b[4:7].isdigit() and b[7:8] == b"\0" else None
    if b[:4] == b"\xfd7zX":
        return "XZ archive" if len(b) >= 12 and zlib.crc32(b[6:8]) == int.from_bytes(b[8:12], "little") else None
    if b[:4] == b"\x01CD0":
        return "disc image"
    if len(b) >= 28:                                                    # Mach-O
        order = ">" if b[0] == 0xfe else "<"
        cpu, _sub, kind, ncmds, cmds = struct.unpack_from(order + "5I", b, 4)
        if cpu & 0xffffff in (7, 12, 18) and 1 <= kind <= 12 and 1 <= ncmds <= 1000 and cmds <= 2**20:
            return "macOS program"
    return None


def attached_program(b):
    """Name of a program or archive attached to a Matroska file, if b holds such an attachment's name."""
    for x in ATTACHED.finditer(b):
        n = int.from_bytes(x[1], "big") & (0x7f if len(x[1]) == 1 else 0x3fff)
        name = b[x.end():x.end() + n].rstrip(b"\0")
        if n <= 1024 and PROGRAM.fullmatch(name):
            return name.decode("utf-8", "replace")
    return None


def _vint(b, i, keep=False):
    """Matroska's variable-length number at i: (value, next i). Unknown length is -1."""
    n = 9 - b[i].bit_length() if i < len(b) and b[i] else 9
    if n > 8 or i + n > len(b):
        return None, i
    v = int.from_bytes(b[i:i + n], "big")
    if not keep:
        v &= (1 << 7 * n) - 1
        v = -1 if v == (1 << 7 * n) - 1 else v
    return v, i + n


def end_of_media(m, size):
    """Offset where the video's own structure ends, or None when the format doesn't say."""
    head = bytes(m[:12])
    at = 0
    if head[4:8] in MP4:
        while at + 8 <= size:
            b = m[at:at + 16]
            n = int.from_bytes(b[:4], "big")
            n = int.from_bytes(b[8:16], "big") if n == 1 else n or size - at
            if n < 8 or b[4:8] not in MP4:
                return at
            at += n
        return at
    if head[:4] == b"RIFF" and head[8:] == b"AVI ":
        while m[at:at + 4] == b"RIFF" and at + 12 <= size:
            n = int.from_bytes(m[at + 4:at + 8], "little")
            if n < 4:
                return None                     # never finalised
            at += 8 + n + (n & 1)
        return at
    if head[:4] == b"\x1aE\xdf\xa3":
        while m[at:at + 4] == b"\x1aE\xdf\xa3":
            n, i = _vint(m[at + 4:at + 12], 0)
            if n is None or n < 0:
                return None
            at += 4 + i + n
            if m[at:at + 4] != b"\x18\x53\x80\x67":
                return at
            n, i = _vint(m[at + 4:at + 12], 0)
            if n is None or n < 0:
                return None
            at += 4 + i + n
        return at
    return None


def _tail(m, size):
    end = end_of_media(m, size)
    if end is None or size - end <= SPARE:
        return None
    for i in range(end, size, CHUNK):
        if m[i:i + CHUNK].strip(b"\0"):         # a tail of zeros is an unfinished download, not a payload
            return end, "block of unexplained data"
    return None


def find(path, limit=5):
    """[(offset, what)] for the first few programs or archives anywhere in the file, offset 0 included."""
    out = []
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        if not size:
            return out
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
            if hasattr(m, "madvise"):
                m.madvise(mmap.MADV_SEQUENTIAL)
            mkv = m[:4] == b"\x1aE\xdf\xa3"
            tail = _tail(m, size)
            for start in range(0, size, CHUNK):
                part = m[start:start + CHUNK + OVERLAP]
                for magic in MAGICS:
                    i = part.find(magic)
                    while 0 <= i < CHUNK:
                        what = _check(m, start + i, size)
                        if what:
                            out.append((start + i, what))
                        i = part.find(magic, i + 1)
                for text, what in PLAIN.items():
                    i = part.find(text)
                    while 0 <= i < CHUNK:
                        if text != b"1AY&SY" or re.fullmatch(rb"BZh[1-9]", m[max(0, start + i - 4):start + i]):
                            out.append((start + i, what))
                            break
                        i = part.find(text, i + 1)
                diff = (int.from_bytes(part[1:], "big") ^ int.from_bytes(part[:-1], "big")).to_bytes(max(1, len(part) - 1), "big")
                for stub, d in zip(STUBS, STUB_DIFFS):
                    i = diff.find(d)
                    while 0 <= i < CHUNK:
                        if part[i] != stub[0]:
                            out.append((start + i, "scrambled Windows program"))
                            break
                        i = diff.find(d, i + 1)
                if mkv:
                    i = part.find(b"\x61\xa7")
                    while 0 <= i < CHUNK:
                        n, k = _vint(m[start + i + 2:start + i + 10], 0)
                        if n and m[start + i + 2 + k] == 0x46 and attached_program(m[start + i:start + i + 1024]):
                            out.append((start + i, "program or archive attached to the video"))
                        i = part.find(b"\x61\xa7", i + 1)
                if len(out) >= limit:
                    break
    if tail and not any(o >= tail[0] for o, _ in out):
        out.append(tail)
    out.sort()
    del out[limit:]
    return out


if __name__ == "__main__":
    found = False
    for p in sys.argv[1:]:
        hits = find(p)
        found |= bool(hits)
        print(f"{p}: " + ("; ".join(f"{w} at byte {o:,}" for o, w in hits) or "nothing hidden found"))
    sys.exit(found)
