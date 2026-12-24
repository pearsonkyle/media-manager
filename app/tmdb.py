"""TMDB: movies, trending, streaming-service discovery, watch providers, TMDB<->TVmaze linking.
Credentials live in config.toml ([tmdb] read_token / api_key), never in code."""
import asyncio, hashlib, itertools, json, time
import httpx
from . import simkl
from .config import CFG, CACHE

TOKEN = CFG["tmdb"].get("read_token") or ""
KEY = CFG["tmdb"].get("api_key") or ""
REGION = CFG["tmdb"].get("region") or "US"
DIR = CACHE / "tmdb"
DIR.mkdir(parents=True, exist_ok=True)
IMG = "https://image.tmdb.org/t/p/"
_client = None

# curated services: TMDB provider ids (OR'ed) - includes the add-on channel variants
PROVIDERS = [
    ("netflix", "Netflix", [8], "/pbpMk2JmcoNnQwx5JGpXngfoWtp.jpg"),
    ("max", "HBO Max", [1899, 1825], "/skypuy7SXuugIQeYg0IglmzoKaS.png"),
    ("disney", "Disney+", [337], "/97yvRBw1GzX7fXprcF80er19ot.jpg"),
    ("hulu", "Hulu", [15], "/bxBlRPEPpMVDc4jMhSrTf2339DW.jpg"),
    ("prime", "Prime Video", [9, 613], "/gMZdpavHmxFNnLpMHwVxfqeux2g.png"),
    ("apple", "Apple TV+", [350], "/v9SnyvYt0U3KGgBH3Sbh3z4yODe.png"),
    ("paramount", "Paramount+", [2303, 2616, 582, 1853], "/4N4BMd0Mm0kHAmF7RZgL5lW3cwc.png"),
    ("peacock", "Peacock", [386, 387], "/a1UIdq5BrkcAxnxcUhFsNbXnxeu.png"),
    ("amc", "AMC+", [526, 528], "/wsCUflcmL4dCkzBUaGP8cj1cTkh.png"),
    ("crunchyroll", "Crunchyroll", [283, 1968], "/uFL3c4Cq8M6WoLymlC5Y8bmGytV.png"),
    ("starz", "Starz", [43, 1794], "/h25xjouKmiSmFiiqw0aDXbxGZo7.png"),
]
SORTS = {"popularity": "popularity.desc", "rating": "vote_average.desc", "newest": None}


class TMDBError(Exception):
    pass


def enabled():
    return bool(TOKEN or KEY)


async def get(path, params=None, ttl=86400):
    if not enabled():
        raise TMDBError("TMDB not configured")
    params = dict(params or {})
    key = hashlib.sha1((path + json.dumps(params, sort_keys=True)).encode()).hexdigest()
    f = DIR / f"{key}.json"
    stale = None
    if f.exists():
        d = json.loads(f.read_text())
        if time.time() - d["ts"] < ttl:
            return d["data"]
        stale = d["data"]
    global _client
    if _client is None:
        _client = httpx.AsyncClient(base_url="https://api.themoviedb.org/3", timeout=15)
    headers = {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}
    if not TOKEN:
        params["api_key"] = KEY
    try:
        r = await _client.get(path, params=params, headers=headers)
        if r.status_code == 404:
            return None
        r.raise_for_status()
    except httpx.HTTPError as e:
        if stale is not None:
            return stale
        raise TMDBError(f"TMDB: {e}")
    data = r.json()
    f.write_text(json.dumps({"ts": time.time(), "data": data}))
    return data


_genres = {}


async def genres(media):
    if media not in _genres:
        d = await get(f"/genre/{media}/list", ttl=30 * 86400)
        _genres[media] = {g["id"]: g["name"] for g in (d or {}).get("genres", [])}
    return _genres[media]


def poster(p, size="w342"):
    return IMG + size + p if p else None


async def card(m, media=None):
    media = media or m.get("media_type") or ("movie" if "title" in m else "tv")
    g = await genres(media)
    date = m.get("release_date") if media == "movie" else m.get("first_air_date")
    return dict(kind=media, tmdb_id=m["id"], id=m["id"], title=m.get("title") or m.get("name"),
                year=(date or "")[:4], date=date, rating=round(m["vote_average"], 1) if m.get("vote_average") else None,
                votes=m.get("vote_count"), genres=[g[x] for x in m.get("genre_ids", []) if x in g] or
                [x["name"] for x in m.get("genres", [])], image=poster(m.get("poster_path")),
                image_hd=poster(m.get("poster_path"), "original"), backdrop=poster(m.get("backdrop_path"), "w1280"),
                summary=m.get("overview"), popularity=m.get("popularity"), language=m.get("original_language"))


async def cards(results, media=None):
    return [await card(m, media) for m in results if (m.get("media_type") or media) in ("movie", "tv")]


NOT_SERIES = "10763|10764|10766|10767"      # news, reality, soaps, talk shows: daily episodes swamp a popularity sort


async def month_popular(media, page=1):
    """Stand-in for the monthly list when Simkl is unreachable: the most popular films released, or series with an
    episode aired, in the last 30 days."""
    date_key = "air_date" if media == "tv" else "primary_release_date"
    day = lambda ago: time.strftime("%Y-%m-%d", time.localtime(time.time() - ago * 86400))
    params = {f"{date_key}.gte": day(30), f"{date_key}.lte": day(0), "sort_by": "popularity.desc",
              "vote_count.gte": 10, "page": page}
    if media == "tv":
        params["without_genres"] = NOT_SERIES
    d = await get(f"/discover/{media}", params, ttl=6 * 3600)
    return await cards(d["results"], media)


async def month(media="all", page=1):
    """TMDB only trends by day and week. The monthly ranking is Simkl's; TMDB fills in the cards.
    -> (cards, source)"""
    kinds = ("movie", "tv") if media == "all" else (media,)

    async def one(kind, tid):
        try:
            m = await get(f"/{kind}/{tid}", ttl=7 * 86400)
        except TMDBError:
            return None
        return await card(m, kind) if m else None

    try:
        ids = await asyncio.gather(*[simkl.month(k) for k in kinds])
        source = "simkl"
        lists = [await asyncio.gather(*[one(k, i) for i in x[(page - 1) * 20:page * 20]]) for k, x in zip(kinds, ids)]
    except simkl.SimklError:
        source = "tmdb"
        lists = await asyncio.gather(*[month_popular(k, page) for k in kinds])
    # films and series are ranked separately, so alternate them
    return [c for row in itertools.zip_longest(*lists) for c in row if c], source


async def trending(media="all", window="week", page=1):
    d = await get(f"/trending/{media}/{window}", {"page": page}, ttl=3600)
    return await cards(d["results"], None if media == "all" else media)


async def search(q, media="movie"):
    d = await get(f"/search/{media}", {"query": q}, ttl=86400)
    return await cards(d["results"], media)


async def search_multi(q):
    d = await get("/search/multi", {"query": q}, ttl=86400)
    return await cards(d["results"])


def provider(key):
    return next((p for p in PROVIDERS if p[0] == key), None)


async def streaming(key, media="tv", sort="popularity", page=1, genre=None):
    p = provider(key)
    if not p:
        raise TMDBError(f"unknown service {key}")
    params = {"with_watch_providers": "|".join(map(str, p[2])), "watch_region": REGION,
              "with_watch_monetization_types": "flatrate|free|ads", "page": page,
              "sort_by": SORTS.get(sort) or ("first_air_date.desc" if media == "tv" else "primary_release_date.desc")}
    if sort == "rating":
        params["vote_count.gte"] = 200
    if sort == "newest":
        params["first_air_date.lte" if media == "tv" else "primary_release_date.lte"] = time.strftime("%Y-%m-%d")
        params["vote_count.gte"] = 10
    if genre:
        params["with_genres"] = genre
    d = await get(f"/discover/{media}", params, ttl=6 * 3600)
    return await cards(d["results"], media), d.get("total_pages", 1)


ANIMATION = 16


def _is_anime(m, langs):
    return ANIMATION in (m.get("genre_ids") or []) and m.get("original_language") in langs


async def anime(media="tv", sort="popularity", page=1, genre=None, langs=("ja",)):
    """Anime = TMDB animation with a Japanese original language (optionally Chinese/Korean too)."""
    today = time.strftime("%Y-%m-%d")
    date_key = "first_air_date" if media == "tv" else "primary_release_date"
    params = {"with_genres": ",".join(map(str, [ANIMATION] + ([genre] if genre else []))),
              "with_original_language": "|".join(langs), "page": page,
              "sort_by": {"popularity": "popularity.desc", "rating": "vote_average.desc",
                          "newest": f"{date_key}.desc", "airing": "popularity.desc"}.get(sort, "popularity.desc")}
    if sort == "rating":
        params["vote_count.gte"] = 150 if media == "tv" else 300
    if sort == "newest":
        params[f"{date_key}.lte"] = today
        params["vote_count.gte"] = 5
    if sort == "airing" and media == "tv":           # an episode airs within the last/next week
        params["air_date.gte"] = time.strftime("%Y-%m-%d", time.localtime(time.time() - 7 * 86400))
        params["air_date.lte"] = time.strftime("%Y-%m-%d", time.localtime(time.time() + 7 * 86400))
    d = await get(f"/discover/{media}", params, ttl=6 * 3600)
    return await cards(d["results"], media), min(d.get("total_pages", 1), 500)


async def anime_search(q, langs=("ja",)):
    """TV and movie search, keeping only anime (falls back to all animation if nothing matches the languages)."""
    tv, mv = await asyncio.gather(get("/search/tv", {"query": q}, ttl=86400), get("/search/movie", {"query": q}, ttl=86400))
    res = [dict(m, media_type="tv") for m in (tv or {}).get("results", [])] + \
          [dict(m, media_type="movie") for m in (mv or {}).get("results", [])]
    hits = [m for m in res if _is_anime(m, langs)] or [m for m in res if ANIMATION in (m.get("genre_ids") or [])]
    hits.sort(key=lambda m: -(m.get("popularity") or 0))
    return await cards(hits)


async def watch_providers(media, tid):
    d = await get(f"/{media}/{tid}/watch/providers", ttl=86400)
    r = ((d or {}).get("results") or {}).get(REGION) or {}
    out = []
    for kind in ("flatrate", "free", "ads", "rent", "buy"):
        for p in r.get(kind, []):
            out.append(dict(kind=kind, id=p["provider_id"], name=p["provider_name"], logo=poster(p["logo_path"], "w92")))
    return dict(link=r.get("link"), providers=out)


async def movie(tid):
    m = await get(f"/movie/{tid}", {"append_to_response": "external_ids,credits,videos"}, ttl=86400)
    if not m:
        return None
    c = await card(m, "movie")
    c.update(runtime=m.get("runtime"), tagline=m.get("tagline"), imdb_id=m.get("imdb_id"),
             cast=[x["name"] for x in (m.get("credits") or {}).get("cast", [])[:8]],
             director=[x["name"] for x in (m.get("credits") or {}).get("crew", []) if x.get("job") == "Director"],
             trailer=next((f"https://www.youtube.com/watch?v={v['key']}" for v in (m.get("videos") or {}).get("results", [])
                           if v.get("site") == "YouTube" and v.get("type") == "Trailer"), None))
    c["watch"] = await watch_providers("movie", tid)
    return c


async def tv_external(tid):
    return await get(f"/tv/{tid}/external_ids", ttl=30 * 86400)


async def find_tv(imdb=None, tvdb=None):
    """TMDB tv id from an imdb or tvdb id."""
    for src, val in (("imdb_id", imdb), ("tvdb_id", tvdb)):
        if val:
            d = await get(f"/find/{val}", {"external_source": src}, ttl=30 * 86400)
            if d and d.get("tv_results"):
                return d["tv_results"][0]["id"]
    return None
