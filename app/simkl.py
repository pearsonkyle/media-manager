"""Simkl's monthly trending lists: static JSON files, refreshed daily, no key needed.
https://api.simkl.org/api-reference/trending (asks for credit where the list is shown)."""
import json, time

import httpx

from .config import CACHE

URL = "https://data.simkl.in/discover/trending/{}/month_100.json"
APP = {"app-name": "media-dashboard", "app-version": "1.0"}
TTL = 12 * 3600


class SimklError(Exception):
    pass


async def _fetch(kind):
    try:
        async with httpx.AsyncClient(timeout=15, headers={"User-Agent": "media-dashboard/1.0"}) as c:
            r = await c.get(URL.format("tv" if kind == "tv" else "movies"), params=APP)
            r.raise_for_status()
            return r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise SimklError(f"Simkl: {e!r}") from e


async def month(kind):
    """TMDB ids of the 100 most watched films ("movie") or series ("tv") of the last 30 days, best first."""
    f = CACHE / f"simkl-month-{kind}.json"
    old = json.loads(f.read_text()) if f.exists() else None
    if old and time.time() - old["ts"] < TTL:
        return old["ids"]
    try:
        ids = [int(x["ids"]["tmdb"]) for x in await _fetch(kind) if str((x.get("ids") or {}).get("tmdb") or "").isdigit()]
        if not ids:
            raise SimklError("Simkl: empty list")
    except SimklError:
        if old and time.time() - old["ts"] < 7 * 86400:
            return old["ids"]
        raise
    f.write_text(json.dumps({"ts": time.time(), "ids": ids}))
    return ids
