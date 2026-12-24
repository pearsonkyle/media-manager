"""Is a download really the video or subtitle its name says, and free of malware signs? Decided from its bytes.

The rules live in app/checker/, copied from https://huggingface.co/pearsonkyle/magika-safety by scripts/update_checker.py.
Change them there, not here."""
from pathlib import Path

from .checker import formats
from .checker.suspect import suspect


def problem(p: Path, subtitle: bool):
    """None if the file is what its name says, else what's wrong."""
    why = formats.problem(p, subtitle)
    try:
        s = suspect(p)
    except OSError as e:
        return why or f"can't be read ({e.strerror})"
    if s.level == "suspected":
        return f"suspected malware: {s.signs[0][2]}" + (f" ({why})" if why else "")
    return why
