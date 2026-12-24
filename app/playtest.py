"""Does a video really play? Decodes a few frames from its start, middle and end before it's filed.

Decoders parse whatever a stranger put in the file, so this runs in a bubblewrap sandbox: no network, no file but this
one, capped memory and time. Without bubblewrap (or where the system forbids it) the test is skipped, never run bare.
A failure means "have a look", not "malicious": damaged, cut-short and copy-protected files fail too."""
import functools, json, logging, os, shutil, subprocess, sys
from pathlib import Path

DECODE = r"""
import json, resource, sys
resource.setrlimit(resource.RLIMIT_AS, (3 << 30, 3 << 30))
resource.setrlimit(resource.RLIMIT_CPU, (120, 120))
import av

def frames(c, v, want):
    good = bad = 0
    at = None
    for p in c.demux(v):
        try:
            for f in p.decode():
                good += 1
                at = f.time if f.time is not None else at
        except av.error.InvalidDataError:
            bad += 1
        if good >= want or bad > 200:
            break
    return good, at

def picture_ends():
    # seconds into the file of the last picture, by reading all of it (no decoding)
    with av.open("/in") as c:
        v = c.streams.video[0]
        last = max((float(p.pts * p.time_base) for p in c.demux(v) if p.pts is not None), default=0)
        return last - (c.start_time or 0) / 1e6

def why():
    try:
        c = av.open("/in")
    except av.error.FFmpegError:
        return "it can't be opened as a video"
    if not c.streams.video:
        return "it has no picture"
    v = c.streams.video[0]
    if v.codec_context is None:
        return "it's copy-protected or in a format this computer can't decode"
    v.thread_type = "NONE"
    seconds = (c.duration or 0) / 1e6
    try:
        if not frames(c, v, 5)[0]:
            return "nothing plays at the start"
    except av.error.DecoderNotFoundError:
        return "it's copy-protected or in a format this computer can't decode"
    if seconds > 20 and c.format.name != "mpeg":       # DVD files (.vob, .mpg): their clock jumps around
        for name, at in (("middle", .5), ("end", .95)):
            try:
                c.seek(int(seconds * at * 1e6) + (c.start_time or 0))
                ok, landed = frames(c, v, 1)
            except av.error.FFmpegError:
                ok, landed = 0, None
            if not ok:
                return f"nothing plays near the {name}: it may be damaged or cut short"
            # a jump past the last good frame lands on that frame. Healthy files land within about 13 seconds
            if landed is not None:
                landed -= (c.start_time or 0) / 1e6
                short = seconds * at - max(20, seconds * .02)
                if landed < short:
                    landed = picture_ends()             # a healthy file with a poor index can't jump either
                if landed < short:
                    return f"the picture stops after {landed / 60:.0f} of {seconds / 60:.0f} minutes: it may be cut short"
    return None

print(json.dumps(why()))
"""


def _sandbox(path, code):
    base = os.path.dirname(os.path.dirname(os.path.realpath(sys.executable)))
    args = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for d in dict.fromkeys((base, sys.prefix)):         # this Python and its packages
        if not d.startswith("/usr"):
            args += ["--ro-bind", d, d]
    return args + ["--ro-bind", str(path), "/in", sys.executable, "-I", "-c", code]


@functools.lru_cache(1)
def available():
    ok = False
    if shutil.which("bwrap"):
        try:
            ok = subprocess.run(_sandbox("/dev/null", "import av"), capture_output=True, timeout=20).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            pass
    if not ok:
        logging.getLogger("uvicorn.error").warning("Playback test is off: it needs bubblewrap (apt install bubblewrap) and PyAV")
    return ok


def problem(path: Path):
    """None if it plays (or the test can't run here), else what's wrong."""
    if not available():
        return None
    try:
        r = subprocess.run(_sandbox(path, DECODE), capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return "playing it took too long"
    except OSError:
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return "the player crashed on it"
