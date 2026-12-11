"""Organizer panel: runs organizer/organize.py (plan / apply) as a subprocess with the dashboard's venv,
and reads its out/plan.tsv + out/report.md. The organizer itself is not modified."""
import asyncio, collections, json, os, shutil, sys, time
from pathlib import Path

from . import library, plex, store
from .config import DATA, ORGANIZER, ORGANIZER_DATA

OUT = ORGANIZER_DATA / "out"
PY = Path(sys.executable)       # the dashboard's own venv has guessit etc.
BACKUPS = DATA / "organizer-backups"
state = dict(running=None, started=None, finished=None, rc=None, log="")
_lock = asyncio.Lock()


def read_plan():
    f = OUT / "plan.tsv"
    if not f.exists():
        return None
    rows = []
    with open(f) as fh:
        next(fh, None)
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) >= 2:
                rows.append(dict(action=parts[0], src=parts[1], dst=parts[2] if len(parts) > 2 else "",
                                 note=parts[3] if len(parts) > 3 else ""))
    return dict(rows=rows, mtime=f.stat().st_mtime)


def summary():
    p = read_plan()
    report = OUT / "report.md"
    out = dict(state=state, plan=None, report=None, report_mtime=None, organizer=str(ORGANIZER),
               venv_ok=PY.exists())
    if report.exists():
        out["report"] = report.read_text(errors="replace")
        out["report_mtime"] = report.stat().st_mtime
    if p:
        counts = collections.Counter(r["action"] for r in p["rows"])
        missing = sum(1 for r in p["rows"] if not os.path.exists(r["src"]))
        deletes = [r for r in p["rows"] if r["action"].startswith("delete_")]
        moves = [r for r in p["rows"] if r["action"] == "move"]
        out["plan"] = dict(mtime=p["mtime"], applied=store.kv_get("organizer_applied_mtime") == p["mtime"], counts=dict(counts), total=len(p["rows"]), missing_src=missing,
                           deletes=deletes, moves_sample=moves[:300], moves_total=len(moves),
                           conflicts=pipeline_conflicts(p["rows"]))
    snap = plex.snapshot()
    f = snap["freshness"]
    out["plex"] = dict(f, ratio=(f["on_disk"] / f["indexed"]) if f.get("indexed") else None,
                       plan_allowed=not f.get("indexed") or f["on_disk"] >= 0.9 * f["indexed"])
    return out


def pipeline_conflicts(rows):
    """Plan rows that would touch a download the pipeline hasn't finished with."""
    pending = [dict(r) for r in store.db().execute(
        "select hash, name, content_path, state from items where state in ('downloading','finished','filing','review')")]
    roots = [(Path(r["content_path"]), r) for r in pending if r.get("content_path")]
    hits = []
    for row in rows:
        s = Path(row["src"])
        for root, it in roots:
            if s == root or root in s.parents:
                hits.append(dict(src=row["src"], action=row["action"], item=it["name"], state=it["state"]))
                break
    return hits[:50]


async def _run(args, label):
    state.update(running=label, started=time.time(), finished=None, rc=None, log="")
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    p = await asyncio.create_subprocess_exec(str(PY), str(ORGANIZER / "organize.py"), *args, cwd=str(ORGANIZER_DATA),
                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                                             stdin=asyncio.subprocess.DEVNULL, env=env)
    buf = []
    async for line in p.stdout:
        buf.append(line.decode(errors="replace"))
        state["log"] = "".join(buf[-200:])
    rc = await p.wait()
    state.update(running=None, finished=time.time(), rc=rc)
    return rc


def _backup():
    BACKUPS.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d-%H%M%S")
    for n in ("plan.tsv", "report.md"):
        if (OUT / n).exists():
            shutil.copy2(OUT / n, BACKUPS / f"{ts}-{n}")


async def run_plan(force=False):
    if not PY.exists():
        raise RuntimeError(f"organizer venv missing: {PY}")
    if not library.mounted():
        raise RuntimeError("the media drive is not mounted")
    if _lock.locked():
        raise RuntimeError("the organizer is already running")
    async with _lock:
        await asyncio.to_thread(_backup)
        return await _run(["plan"] + (["--force"] if force else []), "plan")


async def run_apply(confirm: dict):
    """Only applies the exact plan you were shown: counts and plan time must match what's on disk now."""
    if not library.mounted():
        raise RuntimeError("the media drive is not mounted")
    p = read_plan()
    if not p:
        raise RuntimeError("no plan to apply")
    counts = dict(collections.Counter(r["action"] for r in p["rows"]))
    if confirm.get("counts") != counts or abs(float(confirm.get("mtime", 0)) - p["mtime"]) > 1e-3:
        raise RuntimeError("the plan changed since you looked at it; review it again")
    if pipeline_conflicts(p["rows"]) and not confirm.get("conflicts_ok"):
        raise RuntimeError("the plan touches downloads the pipeline hasn't filed yet")
    if _lock.locked():
        raise RuntimeError("the organizer is already running")
    if store.kv_get("organizer_applied_mtime") == p["mtime"]:
        raise RuntimeError("this plan was already applied from the dashboard; run a new plan")
    async with _lock:
        rc = await _run(["apply"], "apply")
    if rc == 0:
        store.kv_set("organizer_applied_mtime", p["mtime"])
    library.invalidate()
    return rc


# ---------------------------------------------------------------- "Needs a decision": act on what the plan left alone
DECISIONS_LOG = DATA / "organizer-decisions.jsonl"      # append-only record of what was deleted from here
VIDEO = {".mkv", ".mp4", ".avi", ".m4v", ".mpg", ".mpeg", ".mov", ".wmv", ".ts", ".m2ts", ".webm", ".flv", ".divx"}
SUBS = {".srt", ".ass", ".ssa", ".sub", ".idx", ".vtt", ".sup", ".smi"}
GROUPS = [  # (key, label, hint, test on the reason)
    ("subtitle", "Subtitles without a video", "Usually left over from a release whose video was replaced or moved. "
     "Safe to delete unless you want to attach them by hand.", lambda r: r.startswith("subtitle:")),
    ("other", "Other files (audio tracks, documents, archives…)", "Plex ignores these. Commentary audio tracks are "
     "the usual case: keep them if you use them in a player.", lambda r: r.startswith("not a video")),
    ("tv", "Episodes the organizer couldn't number", "Rename to 'Show - S01E02 - Title' or delete if unwanted. "
     "Multi-segment files and shorts are common here.", lambda r: r.startswith("TV file")),
    ("extra", "Bonus videos without an owner", "Extras from a collection folder; move next to their movie in "
     "an 'Other' folder or delete.", lambda r: r.startswith("extra/bonus")),
    ("movie", "Movies without a year", "Add the name to overrides.json movie_names, or rename the file to "
     "'Title (Year).ext'.", lambda r: r.startswith("movie:")),
    ("dupe", "Possible duplicates", "Two copies of the same thing that couldn't be confirmed automatically "
     "(different cut, unreadable length…). Compare and delete the one you don't want.",
     lambda r: r.startswith("possible duplicate")),
    ("plex", "Plex disagrees with the filename", "Informational: check the item in Plex (Fix Match) if it shows "
     "the wrong poster.", lambda r: r.startswith("Plex thinks")),
]


def decisions():
    """The plan's 'Needs a decision' list, grouped, with sizes and whether each file still exists."""
    from .config import CFG
    report = OUT / "report.md"
    if not report.exists():
        return dict(groups=[], total=0, report_mtime=None)
    root = Path(CFG["paths"]["media_root"])
    txt = report.read_text(errors="replace")
    sec = txt[txt.find("Needs a decision"):] if "Needs a decision" in txt else ""
    dismissed = set(store.kv_get("organizer_dismissed", []))
    import re
    by = collections.OrderedDict((g[0], []) for g in GROUPS)
    by["misc"] = []
    for line in sec.splitlines():
        m = re.match(r"- `(.+?)` - (.*)$", line)
        if not m:
            continue
        rel, reason = m.group(1), m.group(2)
        p = root / rel
        try:
            st = p.stat()
            size, exists = st.st_size, p.is_file()
        except OSError:
            size, exists = 0, False
        ext = p.suffix.lower()
        key = next((g[0] for g in GROUPS if g[3](reason)), "misc")
        by[key].append(dict(path=rel, reason=reason, size=size, exists=exists, dismissed=rel in dismissed,
                            kind="video" if ext in VIDEO else "subtitle" if ext in SUBS else "other"))
    meta = {g[0]: g for g in GROUPS}
    groups = [dict(key=k, label=meta[k][1] if k in meta else "Other notes", hint=meta[k][2] if k in meta else "",
                   items=v) for k, v in by.items() if v]
    return dict(groups=groups, total=sum(len(g["items"]) for g in groups), report_mtime=report.stat().st_mtime)


def dismiss(paths, on=True):
    d = set(store.kv_get("organizer_dismissed", []))
    for p in paths:
        (d.add if on else d.discard)(p)
    store.kv_set("organizer_dismissed", sorted(d))


async def delete_files(paths):
    """Delete files listed under 'Needs a decision'. Only regular files under Movies/ or TV Shows/, never anything
    qBittorrent still lists or a download the pipeline is working on, never a source the current plan will move.
    Empty folders left behind are removed. Every deletion is logged; deletions can't be undone."""
    from . import qbit
    from .config import CFG
    from .filing import prune
    root = Path(CFG["paths"]["media_root"])
    libs = [Path(CFG["paths"]["movies"]), Path(CFG["paths"]["tv"])]
    listed = {r["path"] for g in decisions()["groups"] for r in g["items"]}
    try:
        busy = [Path(t.get("content_path") or "") for t in await qbit.torrents()]
    except Exception as e:
        raise RuntimeError(f"can't check qBittorrent ({e}); not deleting anything while it's unreachable")
    pending = [Path(r["content_path"]) for r in store.db().execute(
        "select content_path from items where state in ('downloading','finished','filing','review')") if r["content_path"]]
    plan = read_plan()
    plan_srcs = {r["src"] for r in (plan or {}).get("rows", [])}
    done, refused = [], []
    for rel in paths:
        p = (root / rel)
        why = None
        if rel not in listed:
            why = "not in the current 'Needs a decision' list"
        elif ".." in Path(rel).parts or not any(lib in p.parents for lib in libs):
            why = "outside Movies/TV Shows"
        elif p.is_symlink() or not p.is_file():
            why = "not a regular file (already gone?)"
        elif any(b == p or b in p.parents for b in busy + pending if str(b) not in ("", ".")):
            why = "belongs to a download that is still active"
        elif str(p) in plan_srcs:
            why = "the current plan moves this file"
        if why:
            refused.append(dict(path=rel, why=why))
            continue
        size = p.stat().st_size
        p.unlink()
        done.append(dict(path=rel, size=size))
        with open(DECISIONS_LOG, "a") as f:
            f.write(json.dumps(dict(action="delete", path=str(p), size=size, ts=time.time())) + "\n")
    prune([(root / d["path"]).parent for d in done], libs)
    return dict(deleted=done, refused=refused, freed=sum(d["size"] for d in done))
