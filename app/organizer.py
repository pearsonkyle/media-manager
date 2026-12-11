"""Organizer panel: runs ~/Programs/misc/media-organizer/organize.py (plan / apply) as a subprocess with its own venv,
and reads its out/plan.tsv + out/report.md. The organizer itself is not modified."""
import asyncio, collections, os, shutil, time
from pathlib import Path

from . import library, plex, store
from .config import DATA, ORGANIZER

OUT = ORGANIZER / "out"
PY = ORGANIZER / ".venv" / "bin" / "python"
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
    p = await asyncio.create_subprocess_exec(str(PY), str(ORGANIZER / "organize.py"), *args, cwd=str(ORGANIZER),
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
