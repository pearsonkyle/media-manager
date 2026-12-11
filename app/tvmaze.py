"""TVmaze client: ~18 requests / 10 s, disk cache with TTLs, stale data served if the network fails."""
import asyncio, hashlib, json, time
import httpx
from urllib.parse import quote
from .config import CACHE

BASE = "https://api.tvmaze.com"
DAY, HOUR = 86400, 3600
DIR = CACHE / "tvmaze"
DIR.mkdir(parents=True, exist_ok=True)

_client = None
_stamps = []
_lock = asyncio.Lock()
_inflight = {}


class TVmazeError(Exception):
    pass


def client():
    global _client
    if _client is None:
        _client = httpx.AsyncClient(base_url=BASE, timeout=20, follow_redirects=True,
                                    headers={"User-Agent": "media-dashboard/1.0"})
    return _client


async def _throttle():
    async with _lock:
        while True:
            now = time.monotonic()
            _stamps[:] = [t for t in _stamps if now - t < 10]
            if len(_stamps) < 18:
                _stamps.append(now)
                return
            await asyncio.sleep(10 - (now - _stamps[0]) + 0.05)


def _path(url):
    return DIR / (hashlib.sha1(url.encode()).hexdigest() + ".json")


def cached(url):
    p = _path(url)
    if p.exists():
        d = json.loads(p.read_text())
        return d["data"], d["ts"]
    return None, 0


async def get(url, ttl=DAY, allow_404=False, transform=None):
    data, ts = cached(url)
    if data is not None and time.time() - ts < ttl:
        return data
    if url in _inflight:
        return await _inflight[url]
    fut = asyncio.get_running_loop().create_future()
    _inflight[url] = fut
    try:
        result = await _fetch(url, data, allow_404, transform)
        fut.set_result(result)
        return result
    except Exception as e:
        fut.set_exception(e)
        fut.exception()          # mark retrieved
        raise
    finally:
        _inflight.pop(url, None)


async def _fetch(url, stale, allow_404, transform=None):
    for attempt in range(4):
        await _throttle()
        try:
            r = await client().get(url)
        except httpx.HTTPError as e:
            if stale is not None:
                return stale
            if attempt == 3:
                raise TVmazeError(f"TVmaze unreachable: {e}")
            await asyncio.sleep(1 + attempt)
            continue
        if r.status_code == 429:
            await asyncio.sleep(2 + 2 * attempt)
            continue
        if r.status_code == 404:
            if allow_404:
                _path(url).write_text(json.dumps({"ts": time.time(), "data": None}))
                return None
            raise TVmazeError(f"TVmaze 404 for {url}")
        if r.status_code >= 400:
            if stale is not None:
                return stale
            raise TVmazeError(f"TVmaze HTTP {r.status_code} for {url}")
        data = r.json()
        if transform:
            data = transform(data)
        _path(url).write_text(json.dumps({"ts": time.time(), "data": data}))
        return data
    if stale is not None:
        return stale
    raise TVmazeError("TVmaze rate limit")


# ---- convenience
async def search(q):
    return [r["show"] for r in await get(f"/search/shows?q={quote(q)}", ttl=DAY)]


async def show_full(tid):
    return await get(f"/shows/{tid}?embed[]=episodes&embed[]=seasons", ttl=DAY)


async def episodes_with_specials(tid):
    return await get(f"/shows/{tid}/episodes?specials=1", ttl=DAY)


async def lookup(thetvdb=None, imdb=None):
    if thetvdb:
        r = await get(f"/lookup/shows?thetvdb={thetvdb}", ttl=30 * DAY, allow_404=True)
        if r:
            return r
    if imdb:
        return await get(f"/lookup/shows?imdb={imdb}", ttl=30 * DAY, allow_404=True)
    return None


async def schedule_web(date):
    return await get(f"/schedule/web?date={date}", ttl=HOUR)


async def schedule_us(date):
    return await get(f"/schedule?country=US&date={date}", ttl=HOUR)


async def shows_page(n):
    return await get(f"/shows?page={n}", ttl=DAY, allow_404=True)


def card(s):
    """Compact show dict for the UI."""
    if not s:
        return None
    net = (s.get("network") or {}).get("name") or (s.get("webChannel") or {}).get("name") or ""
    img = s.get("image") or {}
    return dict(kind="tv", id=s["id"], tvmaze_id=s["id"], title=s["name"], name=s["name"], year=(s.get("premiered") or "")[:4], rating=(s.get("rating") or {}).get("average"),
                genres=s.get("genres") or [], network=net, status=s.get("status"), weight=s.get("weight") or 0,
                image=img.get("medium"), image_hd=img.get("original"), type=s.get("type"), language=s.get("language"),
                premiered=s.get("premiered"), summary=s.get("summary"))
