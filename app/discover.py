"""Trending / discover from TVmaze: schedules for 'airing now', the /shows index for popularity."""
import asyncio, datetime, json, time
from . import tvmaze
from .config import CACHE

INDEX_FILE = CACHE / "tvmaze-index.json"
state = dict(pages=0, done=False, running=False, error=None, built=0)
_index = []          # compact cards


def _load():
    global _index
    if INDEX_FILE.exists():
        d = json.loads(INDEX_FILE.read_text())
        _index = d["shows"]
        state.update(done=True, built=d["ts"], pages=d.get("pages", 0))


_load()


def _compact(page):
    return [{k: v for k, v in tvmaze.card(s).items() if k != "summary"} for s in page]


async def build_index(force=False):
    """Walk /shows?page=N (≈350 pages). Paced at ~1 req/s so interactive requests keep their budget."""
    global _index
    if state["running"] or (not force and state["done"] and time.time() - state["built"] < 86400):
        return
    state.update(running=True, error=None, pages=0)
    shows, n = [], 0
    try:
        while True:
            page = await tvmaze.get(f"/shows?page={n}", ttl=86400, allow_404=True, transform=_compact)
            if not page:
                break
            shows += page
            n += 1
            state["pages"] = n
            await asyncio.sleep(0.6)
        _index = shows
        INDEX_FILE.write_text(json.dumps({"ts": time.time(), "pages": n, "shows": shows}))
        state.update(done=True, built=time.time())
    except Exception as e:
        state["error"] = str(e)
    finally:
        state["running"] = False


async def airing(days=1):
    today = datetime.date.today()
    seen = {}
    dates = [(today - datetime.timedelta(days=i)).isoformat() for i in range(days)]
    results = await asyncio.gather(*[f(d) for d in dates for f in (tvmaze.schedule_web, tvmaze.schedule_us)],
                                   return_exceptions=True)
    for res in results:
        if isinstance(res, Exception):
            continue
        for ep in res:
            s = ep.get("show") or (ep.get("_embedded") or {}).get("show")
            if not s:
                continue
            c = tvmaze.card(s)
            c["episode"] = f"S{ep.get('season') or 0:02d}E{ep.get('number') or 0:02d} {ep.get('name') or ''}".strip()
            if s["id"] not in seen or c["weight"] > seen[s["id"]]["weight"]:
                seen[s["id"]] = c
    return sorted(seen.values(), key=lambda c: (c["weight"], c["rating"] or 0), reverse=True)


def ranked(tab, genre=None, english=True, limit=120):
    shows = _index
    if english:
        shows = [s for s in shows if s.get("language") in ("English", None)]
    if genre:
        shows = [s for s in shows if genre in (s.get("genres") or [])]
    if tab == "popular":
        shows = [s for s in shows if s.get("status") == "Running"]
        key = lambda s: (s["weight"], s["rating"] or 0)
    elif tab == "top":
        shows = [s for s in shows if s["weight"] >= 85 and s["rating"]]
        key = lambda s: (s["rating"], s["weight"])
    elif tab == "new":
        cutoff = (datetime.date.today() - datetime.timedelta(days=180)).isoformat()
        shows = [s for s in shows if (s.get("premiered") or "") >= cutoff]
        key = lambda s: (s["weight"], s["rating"] or 0)
    else:
        key = lambda s: (s["weight"], s["rating"] or 0)
    return sorted(shows, key=key, reverse=True)[:limit]


def genres():
    g = {}
    for s in _index:
        for x in s.get("genres") or []:
            g[x] = g.get(x, 0) + 1
    return sorted(g, key=g.get, reverse=True)
