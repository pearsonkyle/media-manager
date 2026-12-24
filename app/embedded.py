"""Find programs and archives hidden anywhere inside a file: glued on the front, stuck on the end, or attached in the
middle. Reads the whole file and checks each candidate's structure, not just its first bytes, so random video data
doesn't set it off. Standard library only.

    python embedded.py FILE...        prints what it finds; exit status 1 if anything was found
"""
import mmap, re, struct, sys

MAGICS = [b"MZ", b"\x7fELF", b"PK\x03\x04", b"Rar!\x1a\x07", b"7z\xbc\xaf\x27\x1c", b"MSCF\0\0\0\0",
          b"L\0\0\0\x01\x14\x02\0\0\0\0\0\xc0\0\0\0\0\0\0\x46", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
          b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe"]
CHUNK, OVERLAP = 8 * 2**20, 32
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
    if len(b) >= 28:                                                    # Mach-O
        order = ">" if b[0] == 0xfe else "<"
        cpu, _sub, kind, ncmds, cmds = struct.unpack_from(order + "5I", b, 4)
        if cpu & 0xffffff in (7, 12, 18) and 1 <= kind <= 12 and 1 <= ncmds <= 1000 and cmds <= 2**20:
            return "macOS program"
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
            for start in range(0, size, CHUNK):
                part = m[start:start + CHUNK + OVERLAP]
                for magic in MAGICS:
                    i = part.find(magic)
                    while 0 <= i < CHUNK:
                        what = _check(m, start + i, size)
                        if what:
                            out.append((start + i, what))
                        i = part.find(magic, i + 1)
                if len(out) >= limit:
                    break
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
