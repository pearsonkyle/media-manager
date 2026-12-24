"""Does this program or script look like malware? Static checks only: files are read, never run.

    python suspect.py FILE...            exit status 1 if anything is suspected

Each sign adds points, and the reasons are always listed. 7 points or more is "suspected", 4 to 6 is "caution".
No signs is not proof that a file is safe: this is not a virus scanner and knows no virus signatures.
"""
import json, math, re, struct, sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

_R = json.loads((Path(__file__).resolve().parent / "suspect_rules.json").read_text())
RULES = [(r["id"], r["points"], r["why"], [re.compile(p, re.I) for p in r["all"]]) for r in _R["rules"]]
SUSPECTED, CAUTION = _R["suspected"], _R["caution"]
LIMIT = 8 * 2**20                                   # text read from each file
RUNS = r"exe|scr|com|pif|bat|cmd|ps1|vbs|vbe|js|jse|wsf|hta|lnk|msi"          # not jar: Android builds make icon.png.jar
SAFE = r"pdf|docx?|xlsx?|pptx?|txt|jpe?g|png|gif|mp[34]|mkv|avi|srt|wav|zip|vpk|bsp|vtf|mdl"
INJECT = {"WriteProcessMemory", "CreateRemoteThread", "NtCreateThreadEx", "QueueUserAPC", "NtUnmapViewOfSection", "VirtualAllocEx",
          "SetThreadContext"}


@dataclass
class Report:
    level: str = "no signs"
    score: int = 0
    signs: list = field(default_factory=list)       # [(id, points, why)]

    def add(self, id, points, why):
        if id not in (s[0] for s in self.signs):
            self.signs.append((id, points, why)); self.score += points
            self.level = "suspected" if self.score >= SUSPECTED else "caution" if self.score >= CAUTION else "no signs"


def name_signs(name, r):
    if re.search("[\u202a-\u202e\u2066-\u2069]", name):
        r.add("reversed-name", 10, "uses hidden characters to disguise its name")
    if re.search(rf"\.({SAFE})\s*\.({RUNS})$", name, re.I):
        r.add("double-extension", 7, "pretends to be a document or media file by name")
    if re.search(rf"\s{{8,}}\.({RUNS})$", name, re.I):
        r.add("padded-name", 7, "pushes its real extension out of view")


def text_signs(text, r):
    for id, points, why, patterns in RULES:
        if all(p.search(text) for p in patterns):
            r.add(id, points, why)
    if len(set(re.findall(r"\b_0x[0-9a-f]{4,6}\b", text))) >= 20:
        r.add("js-scrambled", 5, "JavaScript names are scrambled to hide what it does")


def _entropy(b):
    n = len(b)
    return -sum(c / n * math.log2(c / n) for c in Counter(b).values()) if n else 0


def _imports(b, sections, rva, wide):
    def at(v):
        return next((v - a + o for a, n, o in sections if a <= v < a + n), None)
    names, i, libs = set(), at(rva), 0
    while i is not None and i + 20 <= len(b) and libs < 512:
        look, _, _, lib, first = struct.unpack_from("<5I", b, i)
        if not lib:
            break
        libs += 1; i += 20; t = at(look or first); step, flag = (8, 1 << 63) if wide else (4, 1 << 31)
        for _ in range(4096):
            if t is None or t + step > len(b):
                break
            v = int.from_bytes(b[t:t + step], "little"); t += step
            if not v:
                break
            p = None if v & flag else at(v & 0x7fffffff)
            if p:
                names.add(b[p + 2:p + 66].split(b"\0")[0].decode("latin1"))
    return names


def program_signs(b, r):
    """Windows programs: how it is packed and which system calls it asks for."""
    try:
        pe = struct.unpack_from("<I", b, 60)[0]
        if b[pe:pe + 4] != b"PE\0\0":
            return
        count, opt = struct.unpack_from("<H", b, pe + 6)[0], struct.unpack_from("<H", b, pe + 20)[0]
        wide = struct.unpack_from("<H", b, pe + 24)[0] == 0x20b
        table, sections = pe + 24 + opt, []
        for i in range(min(count, 96)):
            name, vs, va, rs, ro = struct.unpack_from("<8s4I", b, table + 40 * i)
            flags = struct.unpack_from("<I", b, table + 40 * i + 36)[0]
            sections.append((va, max(vs, rs), ro))
            if flags & 0x20000000:
                if flags & 0x80000000:
                    r.add("writable-code", 3, "program can rewrite its own code")
                if rs > 4096 and _entropy(b[ro:ro + min(rs, 2**20)]) > 7.4:
                    r.add("packed", 3, "program code is packed or encrypted")
        imports = _imports(b, sections, struct.unpack_from("<I", b, pe + 24 + (112 if wide else 96) + 8)[0], wide)
        names = {n[:-1] if n[-1:] in "AW" and n[:-1] in ("SetWindowsHookEx",) else n for n in imports}
        if "WriteProcessMemory" in names and len(names & INJECT) >= 3:
            r.add("injects", 4, "asks for the calls used to write code into other programs")
        if {"SetWindowsHookEx", "GetAsyncKeyState"} <= names and "InternetOpenUrlA" in names | {n.replace("W", "A") for n in names}:
            r.add("watches-keys", 4, "can watch key presses and go online")
    except (struct.error, IndexError):
        r.add("damaged-program", 3, "program headers are damaged")


def container_signs(b, r):
    low = b.lower()
    if b[:4] == b"PK\3\4":
        if b"vbaproject.bin" in low:
            r.add("macros", 4, "Office file contains macros")
        if re.search(rb"[^\0-\x1f]{0,200}\.(docx?|pdf|jpe?g|png|mp4|mkv|txt)\s*\.(exe|scr|js|vbs|lnk|bat|cmd)PK", b, re.I):
            r.add("double-extension", 7, "contains a program named like a document or media file")
    elif b[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" and "_VBA_PROJECT".encode("utf-16le") in b:
        r.add("macros", 4, "Office file contains macros")
    elif b[:8] == b"L\0\0\0\x01\x14\x02\0":
        t = b.replace(b"\0", b"").decode("latin1")
        if re.search(r"powershell|cmd(\.exe)?|mshta|wscript|rundll32", t, re.I) and re.search(r"https?:|\s-e(nc?)?\s|-w\s+hid|/c\s", t, re.I):
            r.add("shortcut-command", 8, "shortcut runs a hidden command")
        text_signs(t, r)


def suspect(path, name=None):
    path, r = Path(path), Report()
    name_signs(name or path.name, r)
    with open(path, "rb") as f:
        b = f.read(64 * 2**20)
    if b[:2] == b"MZ":
        program_signs(b, r)
    elif b[:4] in (b"PK\3\4", b"\xd0\xcf\x11\xe0", b"L\0\0\0"):
        container_signs(b, r)
    elif b[:5] == b"%PDF-" or b"\0" not in b[:4096] or b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        code = "utf-16" if b[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"
        text_signs(b[:LIMIT].decode(code, "replace"), r)
    return r


if __name__ == "__main__":
    bad = 0
    for p in sys.argv[1:]:
        r = suspect(p); bad += r.level == "suspected"
        print(f"{r.level:9}  {r.score:3}  {p}")
        for id, points, why in r.signs:
            print(f"{'':14} +{points:<2} {why} ({id})")
    sys.exit(bool(bad))
