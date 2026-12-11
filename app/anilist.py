"""AniList (https://anilist.co) public GraphQL API: anime trending, seasons, airing schedule, search, and where each
title streams. No key. AniList allows ~30 requests/minute, so everything is cached on disk and requests are paced."""
import asyncio, hashlib, json, time

import httpx

from .config import CACHE

URL = "https://graphql.anilist.co"
DIR = CACHE / "anilist"
DIR.mkdir(parents=True, exist_ok=True)
MIN_GAP = 2.2            # seconds between requests (~27/min, under AniList's 30/min)
_lock = asyncio.Lock()
_last = [0.0]
SEASONS = ["WINTER", "SPRING", "SUMMER", "FALL"]
GENRES = ["Action", "Adventure", "Comedy", "Drama", "Fantasy", "Horror", "Mahou Shoujo", "Mecha", "Music", "Mystery",
          "Psychological", "Romance", "Sci-Fi", "Slice of Life", "Sports", "Supernatural", "Thriller"]
FORMATS = {"tv": ["TV", "TV_SHORT", "ONA"], "movie": ["MOVIE"], "all": ["TV", "TV_SHORT", "ONA", "MOVIE", "OVA", "SPECIAL"]}

FIELDS = """id idMal siteUrl title { romaji english native } format status episodes duration season seasonYear
  startDate { year month day } averageScore popularity genres coverImage { extraLarge large color } bannerImage
  nextAiringEpisode { episode airingAt } studios(isMain: true) { nodes { name } }"""
DETAIL = FIELDS + """ description(asHtml: false) synonyms source(version: 3) countryOfOrigin
  externalLinks { site type url color icon language }
  trailer { id site }
  relations { edges { relationType(version: 2) node { id title { romaji english } format type seasonYear
    coverImage { large } } } }"""


class AniListError(Exception):
    pass


async def query(q, variables, ttl):
    key = hashlib.sha256(json.dumps([q, variables], sort_keys=True).encode()).hexdigest()
    f = DIR / f"{key}.json"
    stale = None
    if f.exists():
        d = json.loads(f.read_text())
        if time.time() - d["ts"] < ttl:
            return d["data"]
        stale = d["data"]
    async with _lock:
        wait = _last[0] + MIN_GAP - time.time()
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            async with httpx.AsyncClient(timeout=20, headers={"User-Agent": "media-dashboard",
                                                              "Accept": "application/json"}) as c:
                r = await c.post(URL, json={"query": q, "variables": variables})
                _last[0] = time.time()
                if r.status_code == 429:
                    if stale is not None:
                        return stale
                    raise AniListError(f"AniList rate limit; try again in {r.headers.get('Retry-After', '60')}s")
                body = r.json()
                if body.get("errors"):
                    raise AniListError("AniList: " + "; ".join(e.get("message", "?") for e in body["errors"]))
                r.raise_for_status()
        except (httpx.HTTPError, ValueError) as e:
            if stale is not None:
                return stale
            raise AniListError(f"AniList: {e}")
    data = body["data"]
    f.write_text(json.dumps({"ts": time.time(), "data": data}))
    return data


def title_of(m):
    t = m.get("title") or {}
    return t.get("english") or t.get("romaji") or t.get("native") or "?"


def card(m):
    """AniList media -> the dashboard's poster card shape (kind tv/movie, links to /anime/<id>)."""
    year = m.get("seasonYear") or (m.get("startDate") or {}).get("year")
    nxt = m.get("nextAiringEpisode")
    studios = [s["name"] for s in ((m.get("studios") or {}).get("nodes") or [])]
    fmt = (m.get("format") or "").replace("_", " ")
    return dict(kind="movie" if m.get("format") == "MOVIE" else "tv", source="anilist", id=f"al{m['id']}",
                anilist_id=m["id"], mal_id=m.get("idMal"), title=title_of(m),
                romaji=(m.get("title") or {}).get("romaji"), year=str(year or ""),
                rating=round(m["averageScore"] / 10, 1) if m.get("averageScore") else None,
                genres=m.get("genres") or [], image=(m.get("coverImage") or {}).get("extraLarge")
                or (m.get("coverImage") or {}).get("large"), color=(m.get("coverImage") or {}).get("color"),
                network=" · ".join([x for x in [fmt, studios[0] if studios else ""] if x]),
                status=(m.get("status") or "").replace("_", " ").title(), episodes=m.get("episodes"),
                next_episode=nxt["episode"] if nxt else None, next_airing=nxt["airingAt"] if nxt else None,
                popularity=m.get("popularity"), url=m.get("siteUrl"))


def season_now(offset=0):
    t = time.localtime()
    i = (t.tm_mon - 1) // 3 + offset          # Jan-Mar winter, Apr-Jun spring, Jul-Sep summer, Oct-Dec fall
    return SEASONS[i % 4], t.tm_year + i // 4


LIST_Q = """query ($page: Int, $sort: [MediaSort], $season: MediaSeason, $year: Int, $formats: [MediaFormat],
  $genre: String, $search: String, $status: MediaStatus, $minVotes: Int) {
  Page(page: $page, perPage: 30) { pageInfo { hasNextPage lastPage }
    media(type: ANIME, isAdult: false, sort: $sort, season: $season, seasonYear: $year, format_in: $formats,
          genre: $genre, search: $search, status: $status, averageScore_greater: $minVotes) { """ + FIELDS + """ } } }"""


async def browse(view="trending", media="tv", genre="", page=1, search=""):
    v = {"page": page, "formats": FORMATS.get(media, FORMATS["tv"])}
    if genre:
        v["genre"] = genre
    if search:
        v.update(search=search, sort=["SEARCH_MATCH", "POPULARITY_DESC"], formats=FORMATS["all"])
    elif view == "trending":
        v["sort"] = ["TRENDING_DESC", "POPULARITY_DESC"]
    elif view in ("season", "next"):
        s, y = season_now(0 if view == "season" else 1)
        v.update(season=s, year=y, sort=["POPULARITY_DESC"])
    elif view == "top":
        v.update(sort=["SCORE_DESC"], minVotes=60)
    elif view == "popular":
        v["sort"] = ["POPULARITY_DESC"]
    else:
        raise AniListError(f"unknown view {view}")
    ttl = 900 if search else 3 * 3600
    d = await query(LIST_Q, v, ttl)
    p = d["Page"]
    label = None
    if view in ("season", "next") and not search:
        s, y = season_now(0 if view == "season" else 1)
        label = f"{s.title()} {y}"
    return dict(results=[card(m) for m in p["media"]], page=page, pages=p["pageInfo"]["lastPage"] or 1,
                has_next=p["pageInfo"]["hasNextPage"], season=label)


SCHED_Q = """query ($page: Int, $from: Int, $to: Int) {
  Page(page: $page, perPage: 50) { pageInfo { hasNextPage }
    airingSchedules(airingAt_greater: $from, airingAt_lesser: $to, sort: TIME) { episode airingAt
      media { isAdult countryOfOrigin """ + FIELDS + """ } } } }"""


async def schedule(days=7, japan_only=True):
    """Episodes airing from now for `days` days, in time order (up to 4 pages)."""
    now = int(time.time()) // 3600 * 3600          # hour-aligned so the cache key is stable for an hour
    out = []
    for page in range(1, 5):
        d = await query(SCHED_Q, {"page": page, "from": now - 3600, "to": now + days * 86400}, 3600)
        p = d["Page"]
        for s in p["airingSchedules"]:
            m = s["media"]
            if m.get("isAdult") or (japan_only and m.get("countryOfOrigin") not in ("JP", None)):
                continue
            c = card(m)
            c.update(airing_at=s["airingAt"], airing_episode=s["episode"], id=f"al{m['id']}-{s['episode']}")
            out.append(c)
        if not p["pageInfo"]["hasNextPage"]:
            break
    return out


DETAIL_Q = "query ($id: Int) { Media(id: $id, type: ANIME) { " + DETAIL + " } }"


async def detail(aid):
    d = await query(DETAIL_Q, {"id": int(aid)}, 6 * 3600)
    m = d["Media"]
    c = card(m)
    links = m.get("externalLinks") or []
    c.update(description=m.get("description") or "", banner=m.get("bannerImage"), synonyms=m.get("synonyms") or [],
             source_material=(m.get("source") or "").replace("_", " ").title(), duration=m.get("duration"),
             country=m.get("countryOfOrigin"), studios=[s["name"] for s in (m.get("studios") or {}).get("nodes") or []],
             streaming=[dict(site=l["site"], url=l["url"], color=l.get("color"), language=l.get("language"))
                        for l in links if l.get("type") == "STREAMING"],
             links=[dict(site=l["site"], url=l["url"]) for l in links if l.get("type") == "INFO"],
             trailer=f"https://www.youtube.com/watch?v={m['trailer']['id']}" if (m.get("trailer") or {}).get("site") == "youtube" else None,
             native=(m.get("title") or {}).get("native"),
             relations=[dict(type=e["relationType"].replace("_", " ").title(), id=e["node"]["id"],
                             title=title_of(e["node"]), format=(e["node"].get("format") or "").replace("_", " "),
                             year=e["node"].get("seasonYear"), image=(e["node"].get("coverImage") or {}).get("large"))
                        for e in ((m.get("relations") or {}).get("edges") or []) if e["node"].get("type") == "ANIME"])
    return c
