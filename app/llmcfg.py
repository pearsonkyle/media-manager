"""Point the organizer's llm module at the endpoints in config.toml, with model ids read from /v1/models."""
import json, time, urllib.request

import llm  # media-organizer/llm.py (on sys.path via config)

from .config import CFG

_state = {"ts": 0.0, "status": []}


def _models(base):
    with urllib.request.urlopen(base.rstrip("/") + "/models", timeout=2) as r:
        return [m["id"] for m in json.load(r).get("data", [])]


def refresh(force=False):
    """Re-probe at most once a minute. Returns [{base, model, up}] and updates llm.ENDPOINTS (live ones first)."""
    if not force and time.time() - _state["ts"] < 60:
        return _state["status"]
    out = []
    for e in CFG.get("llm", {}).get("endpoints") or [b for b, _m in llm.ENDPOINTS]:
        base, _, pinned = e.partition("|")
        base = base.rstrip("/")
        try:
            ids = _models(base)
            model, up = (pinned or (ids[0] if ids else "")), bool(ids)
        except Exception:
            model, up = pinned or "?", False
        out.append(dict(base=base, model=model, up=up))
    llm.ENDPOINTS[:] = [(o["base"], o["model"]) for o in out if o["up"]] + \
                       [(o["base"], o["model"]) for o in out if not o["up"]]
    llm._up.clear()
    _state.update(ts=time.time(), status=out)
    return out
