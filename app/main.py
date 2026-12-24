"""media-dashboard backend.

    python -m app.main                 # this computer only (127.0.0.1)
    python -m app.main --lan           # also your wifi IP, for your phone (token required off-machine)
    python -m app.main --host <ip>     # also a specific address
"""
import argparse, asyncio, hashlib, ipaddress, io, json, os, secrets, socket, subprocess, sys, time, urllib.request
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import anilist, config, discover, library, nlsearch, organizer, upgrades, pipeline, plex, qbit, store, tmdb, torrents, tvmaze, posters
from .config import CFG, CACHE

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "frontend" / "dist"
IMG_DIR = CACHE / "img"
IMG_DIR.mkdir(parents=True, exist_ok=True)
IMG_HOSTS = {"static.tvmaze.com", "image.tmdb.org", "s4.anilist.co", "img.anili.st"}

SERVER = {"lan_urls": [], "port": CFG["server"]["port"], "all": False}


def phone_urls():
    """Current wifi/ethernet URLs (re-read each time, so a DHCP change shows up)."""
    if not SERVER["all"]:
        return SERVER["lan_urls"]
    port = SERVER["port"]
    return [f"http://{ip}:{port}" for ip in lan_ips()]
missing_state = dict(running=False, done=0, total=0, results=None, ts=0, specials=False, error=None)


# ---------------------------------------------------------------- background
async def warm_missing(specials=False):
    if missing_state["running"]:
        return
    missing_state.update(running=True, done=0, error=None)
    try:
        idx = await asyncio.to_thread(library.get)
        shows = list(idx["shows"].values())
        missing_state["total"] = len(shows)
        sem = asyncio.Semaphore(4)

        async def one(sh):
            async with sem:
                try:
                    return await library.completeness(sh, specials)
                except Exception as e:
                    return dict(key=sh["key"], title=sh["title"], year=sh["year"], error=str(e), seasons=[])
                finally:
                    missing_state["done"] += 1
        res = await asyncio.gather(*(one(s) for s in shows))
        missing_state.update(results=res, ts=time.time(), specials=specials)
    except Exception as e:
        missing_state["error"] = str(e)
    finally:
        missing_state["running"] = False


@asynccontextmanager
async def lifespan(_app):
    async def boot():
        for _ in range(300):                 # the drive is mounted with nofail; it can come up after us
            if library.mounted():
                break
            await asyncio.sleep(2)
        try:
            await asyncio.to_thread(library.get)
        except Exception as e:
            print(f"library build failed: {e}", file=sys.stderr)
        upgrades.start_probe()
        asyncio.get_running_loop().run_in_executor(None, posters.warm)
        await warm_missing(CFG["missing"]["include_specials"])

    async def hourly():
        while True:
            await asyncio.sleep(3600)
            await discover.build_index()
            if time.time() - missing_state["ts"] > 6 * 3600:
                await warm_missing(missing_state["specials"])
    tasks = [asyncio.create_task(boot()), asyncio.create_task(discover.build_index()),
             asyncio.create_task(hourly()), asyncio.create_task(qbit.watcher()),
             asyncio.create_task(pipeline.worker())]
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="media-dashboard", lifespan=lifespan)


class StripPrefix:
    """Serve /media/... like /..., so the same build works behind a sub-path proxy and directly."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and (scope["path"] == "/media" or scope["path"].startswith("/media/")):
            scope = dict(scope, path=scope["path"][6:] or "/")
        await self.app(scope, receive, send)


# ---------------------------------------------------------------- auth: this computer is trusted, others need the token
def _is_local(request: Request):
    try:
        # anything relayed by a proxy (tailscale serve) is another device, not this computer
        return ipaddress.ip_address(request.client.host).is_loopback and "x-forwarded-for" not in request.headers
    except Exception:
        return False


def _is_tailnet_owner(request: Request):
    """`tailscale serve` names the caller's account (and discards client-supplied copies of the header).
    Only believed from the proxy on this computer, and never for cross-site browser requests."""
    users = CFG["server"].get("tailscale_users") or []
    return (request.client.host == "127.0.0.1" and request.headers.get("tailscale-user-login") in users
            and request.headers.get("sec-fetch-site") != "cross-site")


SEEN: dict = {}   # other devices that reached the server: ip -> last time, let in?, browser (Settings shows it)


def _seen(request, ok):
    ip = request.client.host if request.client else "?"
    if len(SEEN) > 50 and ip not in SEEN:
        SEEN.pop(min(SEEN, key=lambda k: SEEN[k]["at"]))
    SEEN[ip] = dict(at=time.time(), ok=ok, ua=request.headers.get("user-agent", "")[:160])


@app.middleware("http")
async def auth(request: Request, call_next):
    if _is_local(request):
        return await call_next(request)
    if _is_tailnet_owner(request) or _from_lan(request):
        _seen(request, True)
        return await call_next(request)
    tok = CFG["server"]["auth_token"]
    given = request.query_params.get("token") or request.cookies.get("md_token") or \
        request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    ok = bool(tok and given and secrets.compare_digest(given, tok))
    _seen(request, ok)
    if not ok:
        return Response("<h2 style='font-family:sans-serif'>media-dashboard: open the phone link (with ?token=) "
                        "shown on the computer's Settings page.</h2>", status_code=401, media_type="text/html")
    if request.query_params.get("token") and request.method == "GET" and not request.url.path.startswith("/api/"):
        # the QR link: remember the token in a cookie and drop it from the address bar (history, screenshots, shares)
        from urllib.parse import urlencode
        rest = urlencode([(k, v) for k, v in request.query_params.multi_items() if k != "token"])
        # `tailscale serve --set-path /media` strips the prefix before we see it: put it back.
        prefix = "/media" if "x-forwarded-host" in request.headers else ""
        resp = Response(status_code=303, headers={"location": prefix + request.url.path + (f"?{rest}" if rest else ""),
                                                  "cache-control": "no-store"})
    else:
        resp = await call_next(request)
    if request.query_params.get("token"):
        resp.set_cookie("md_token", tok, httponly=True, samesite="lax", max_age=365 * 86400)
    return resp


app.add_middleware(StripPrefix)   # added last, so it runs before auth


@app.exception_handler(anilist.AniListError)
async def anilist_err(_req, exc):
    return JSONResponse({"detail": str(exc)}, status_code=502)


@app.exception_handler(tvmaze.TVmazeError)
async def tvmaze_err(_req, exc):
    return JSONResponse({"detail": f"TVmaze: {exc}"}, status_code=502)


@app.exception_handler(qbit.QbitError)
async def qbit_err(_req, exc):
    return JSONResponse({"detail": str(exc)}, status_code=502)


@app.exception_handler(torrents.TorlinkError)
async def torlink_err(_req, exc):
    return JSONResponse({"detail": str(exc)}, status_code=502)


@app.exception_handler(tmdb.TMDBError)
async def tmdb_err(_req, exc):
    return JSONResponse({"detail": str(exc)}, status_code=502)


# ---------------------------------------------------------------- status / access
_llm_status = {"ts": 0, "v": None}


def _probe_llm():
    from . import llmcfg
    return llmcfg.refresh(force=True)


@app.get("/api/status")
async def status():
    if time.time() - _llm_status["ts"] > 60:
        _llm_status.update(v=await asyncio.to_thread(_probe_llm), ts=time.time())
    try:
        snap = await asyncio.to_thread(plex.snapshot)
        plex_s = dict(snap["freshness"], fresh=snap["freshness"]["ok"], ok=True, shows=len(snap["shows"]),
                      movies=len(snap["movies"]))
    except Exception as e:
        plex_s = dict(ok=False, error=str(e))
    qb = dict(ok=False)
    try:
        async with httpx.AsyncClient(timeout=2) as c:
            r = await c.get(CFG["qbittorrent"]["api"] + "/app/version")
            qb = dict(ok=r.status_code == 200, version=r.text)
    except Exception as e:
        qb["error"] = f"qBittorrent unreachable ({e.__class__.__name__})"
    return dict(drive=dict(mounted=library.mounted(), path=CFG["paths"]["media_root"]), plex=plex_s, qbittorrent=qb, llm=_llm_status["v"], tmdb=tmdb.enabled(), vpn=await asyncio.to_thread(vpn_status),
                index=discover.state, missing={k: v for k, v in missing_state.items() if k != "results"})


def _cmd(*args, timeout=3):
    import re as _re, shutil
    if not shutil.which(args[0]):
        return None
    try:
        out = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return None
    return _re.sub(r"\x1b\[[0-9;]*[A-Za-z]|^[\s\-\\|/]*\r", "", out, flags=_re.M)


def vpn_status():
    """NordVPN connection for the status dot; None when the nordvpn CLI isn't installed."""
    import re
    out = _cmd("nordvpn", "status")
    if out is None:
        return None
    get = lambda k: (m.group(1).strip() if (m := re.search(rf"{k}:\s*(.+)", out)) else "")
    return dict(connected=get("Status") == "Connected",
                server=" · ".join(x for x in (get("Hostname"), get("City"), get("Country")) if x))


def nordvpn_info():
    """Is NordVPN going to block phones on the wifi? (connected + firewall on + LAN discovery off, no allowlist)"""
    import re as _re
    st, se = _cmd("nordvpn", "status"), _cmd("nordvpn", "settings")
    if st is None or se is None:
        return None
    get = lambda k: (m.group(1).strip().lower() if (m := _re.search(rf"{k}:\s*(.+)", se)) else "")
    connected = bool(_re.search(r"Status:\s*Connected", st))
    lan = get("LAN Discovery") == "enabled"
    firewall = get("Firewall") == "enabled"
    subnets = _re.findall(r"\b(\d+\.\d+\.\d+\.\d+/\d+)", se.split("Allowlisted subnets:")[-1]) if "Allowlisted subnets:" in se else []
    lan_ok = any(ipaddress.ip_address(ip) in ipaddress.ip_network(n, strict=False) for n in subnets for ip in lan_ips())
    return dict(connected=connected, lan_discovery=lan, firewall=firewall, allowlisted=subnets,
                blocks_phone=connected and firewall and not lan and not lan_ok)


def service_info():
    en = (_cmd("systemctl", "--user", "is-enabled", "media-dashboard") or "").strip()
    act = (_cmd("systemctl", "--user", "is-active", "media-dashboard") or "").strip()
    linger = (_cmd("loginctl", "show-user", os.environ.get("USER", ""), "-p", "Linger") or "").strip()
    return dict(enabled=en, active=act, linger=linger.endswith("yes"), this_process_is_service=bool(os.environ.get("INVOCATION_ID")))


@app.get("/api/access")
async def access(request: Request):
    """Phone link + QR. Only shown on this computer (the link carries the token)."""
    if not _is_local(request):
        return dict(lan_urls=phone_urls(), local=False)
    import qrcode, qrcode.image.svg
    tok = CFG["server"]["auth_token"]
    out = []
    for u in phone_urls():
        link = f"{u}/?token={tok}"
        buf = io.BytesIO()
        qrcode.make(link, image_factory=qrcode.image.svg.SvgPathImage, box_size=8).save(buf)
        out.append(dict(url=u, link=link, qr=buf.getvalue().decode()))
    vpn, svc = await asyncio.gather(asyncio.to_thread(nordvpn_info), asyncio.to_thread(service_info))
    return dict(local=True, lan=out, config=str(config.CONFIG_FILE), all_interfaces=SERVER["all"],
                trust_lan=bool(CFG["server"].get("trust_lan")), lan_nets=[str(n) for n in lan_nets()],
                port=SERVER["port"], vpn=vpn, service=svc,
                seen=sorted(({"ip": k, **v} for k, v in SEEN.items()), key=lambda d: -d["at"]))


# ---------------------------------------------------------------- badges
def badge(c):
    if c.get("kind") == "movie":
        y = int(c["year"]) if c.get("year") else None
        hits = library.in_library_movie(c["title"], y, c.get("tmdb_id"))
        c["in_library"] = bool(hits)
        c["have"] = [dict(res=h["res"], size=h["size"], file=h["file"]) for h in hits]
    elif c.get("tvmaze_id"):
        c["in_library"] = library.in_library_show(c)
    else:
        c["in_library"] = library.in_library_tmdb_tv(c.get("tmdb_id"), c["title"], c.get("year"))
    return c


def badges(cards):
    return [badge(c) for c in cards]


# ---------------------------------------------------------------- discover
@app.get("/api/providers")
async def providers():
    logos = {}
    if tmdb.enabled():
        for media in ("tv", "movie"):
            d = await tmdb.get(f"/watch/providers/{media}", {"watch_region": tmdb.REGION}, ttl=7 * 86400)
            for p in (d or {}).get("results", []):
                logos.setdefault(p["provider_id"], tmdb.poster(p["logo_path"], "w92"))
    return [dict(key=k, name=n, logo=next((logos[i] for i in ids if i in logos), None)) for k, n, ids, _ in tmdb.PROVIDERS]


@app.get("/api/discover/tvmaze")
async def api_discover_tvmaze(tab: str = "airing", genre: str = "", english: bool = True):
    if tab == "airing":
        cards = await discover.airing()
        if english:
            cards = [c for c in cards if c.get("language") in ("English", None)]
        if genre:
            cards = [c for c in cards if genre in c["genres"]]
        return dict(results=badges(cards[:150]), index=discover.state)
    if not discover._index:
        return dict(results=[], index=discover.state, building=True)
    return dict(results=badges([dict(c, kind="tv", tvmaze_id=c["id"], title=c["name"])
                                for c in discover.ranked(tab, genre or None, english)]), index=discover.state)


@app.get("/api/discover/trending")
async def api_trending(media: Literal["all", "tv", "movie"] = "all", window: Literal["week", "month"] = "week",
                       page: int = 1):
    if window == "month":
        cards, source = await tmdb.month(media, page)
        return dict(results=badges(cards), source=source)
    return dict(results=badges(await tmdb.trending(media, window, page)), source="tmdb")


@app.get("/api/discover/streaming")
async def api_streaming(service: str, media: str = "tv", sort: str = "popularity", page: int = 1, genre: str = ""):
    res, pages = await tmdb.streaming(service, media, sort, page, genre or None)
    return dict(results=badges(res), pages=pages, page=page)


@app.get("/api/discover/anime")
async def api_anime(media: str = "tv", sort: str = "popularity", page: int = 1, genre: str = "", q: str = "",
                    wide: bool = False):
    langs = ("ja", "zh", "ko") if wide else ("ja",)
    if q.strip():
        return dict(results=badges(await tmdb.anime_search(q.strip(), langs)), pages=1, page=1)
    if media not in ("tv", "movie"):
        raise HTTPException(400, "media must be tv or movie")
    res, pages = await tmdb.anime(media, sort, page, int(genre) if genre.isdigit() else None, langs)
    return dict(results=badges(res), pages=pages, page=page)


# ---------------------------------------------------------------- AniList (anime)
def _al_badge(c):
    names = [x for x in {c["title"], c.get("romaji")} if x]
    y = int(c["year"]) if c.get("year") else None
    if c["kind"] == "movie":
        hits = [h for n in names for h in library.in_library_movie(n, y)]
        c["in_library"] = bool(hits)
    else:
        c["in_library"] = next((k for n in names if (k := library.in_library_tmdb_tv(None, n, y))), None)
    return c


@app.get("/api/anilist")
async def api_anilist(view: str = "trending", media: str = "tv", genre: str = "", page: int = 1, q: str = ""):
    d = await anilist.browse(view, media, genre, page, q.strip())
    d["results"] = [_al_badge(c) for c in d["results"]]
    return d


@app.get("/api/anilist/schedule")
async def api_anilist_schedule(days: int = 7, japan_only: bool = True):
    items = await anilist.schedule(min(max(days, 1), 7), japan_only)
    return dict(results=[_al_badge(c) for c in items], now=int(time.time()))


@app.get("/api/anilist/{aid}")
async def api_anilist_detail(aid: int):
    c = _al_badge(await anilist.detail(aid))
    c["match"] = await _al_match(c)
    return c


async def _al_match(c):
    """The same title on TVmaze (shows) or TMDB (films), so the show page / missing episodes / torrents work."""
    from difflib import SequenceMatcher
    names = [x for x in dict.fromkeys([c["title"], c.get("romaji")] + (c.get("synonyms") or [])[:2]) if x]
    y = int(c["year"]) if c.get("year") else None
    try:
        if c["kind"] == "movie" and tmdb.enabled():
            for n in names:
                for r in await tmdb.search(n, "movie"):
                    ry = int(r["year"]) if r.get("year") else None
                    if (not y or not ry or abs(ry - y) <= 1) and SequenceMatcher(None, library.norm(n), library.norm(r["title"])).ratio() > 0.8:
                        return dict(kind="movie", tmdb_id=r["tmdb_id"], title=r["title"], year=r["year"])
        elif c["kind"] == "tv":
            for n in names:
                for s in await tvmaze.search(n):
                    sy = int(s["premiered"][:4]) if s.get("premiered") else None
                    if (not y or not sy or abs(sy - y) <= 1) and SequenceMatcher(None, library.norm(n), library.norm(s["name"])).ratio() > 0.8:
                        return dict(kind="tv", tvmaze_id=s["id"], title=s["name"], year=(s.get("premiered") or "")[:4])
    except Exception:
        return None
    return None


@app.get("/api/genres")
async def api_genres(source: str = "tvmaze", media: str = "tv"):
    if source == "tmdb":
        g = await tmdb.genres(media)
        return [dict(id=k, name=v) for k, v in g.items()]
    return [dict(id=x, name=x) for x in (discover.genres() or nlsearch.GENRES)]


# ---------------------------------------------------------------- search
@app.get("/api/search")
async def api_search(q: str, kind: str = "shows"):
    if kind == "movies":
        return dict(results=badges(await tmdb.search(q, "movie")))
    if kind == "all":
        shows, movies = await asyncio.gather(tvmaze.search(q), tmdb.search(q, "movie") if tmdb.enabled() else asyncio.sleep(0, []))
        nq = library.norm(q)

        def rank(c):
            nt = library.norm(c["title"])
            pop = (c.get("weight") or 0) / 100 if c["kind"] == "tv" else min((c.get("popularity") or 0) / 50, 1)
            m = 0 if nt == nq else 1 if nt.startswith(nq) else 2 if nq in nt else 3
            return (m, -pop)
        merged = sorted([tvmaze.card(s) for s in shows] + list(movies or []), key=rank)
        return dict(results=badges(merged))
    return dict(results=badges([tvmaze.card(s) for s in await tvmaze.search(q)]))


@app.get("/api/nlsearch")
async def api_nlsearch(q: str):
    try:
        r = await nlsearch.search(q)
    except nlsearch.LLMDown as e:
        raise HTTPException(503, str(e))
    r["results"] = badges([dict(c, kind="tv", tvmaze_id=c["id"], title=c["name"]) for c in r["results"]])
    return r


# ---------------------------------------------------------------- details
async def _tmdb_for_tvmaze(full):
    ext = full.get("externals") or {}
    if not tmdb.enabled():
        return None
    try:
        tid = await tmdb.find_tv(ext.get("imdb"), ext.get("thetvdb"))
        return dict(tmdb_id=tid, watch=await tmdb.watch_providers("tv", tid)) if tid else None
    except tmdb.TMDBError:
        return None


@app.get("/api/tvshow/{tid}")
async def api_tvshow(tid: int, specials: bool = False):
    """Any TVmaze show, with per-episode library status when I have it and where it streams."""
    full = await tvmaze.show_full(tid)
    card = tvmaze.card(full)
    tm = await _tmdb_for_tvmaze(full)
    key = library.in_library_show(card)
    if key:
        idx = await asyncio.to_thread(library.get)
        c = await library.completeness(idx["shows"][key], specials)
        c["show"] = card
    else:
        seasons = {}
        for e in full["_embedded"]["episodes"]:
            if e.get("number") is None:
                continue
            d = seasons.setdefault(e["season"], dict(season=e["season"], episodes=[], aired=0, have=0, missing=[],
                                                     upcoming=0))
            d["episodes"].append(dict(number=e["number"], name=e["name"], airdate=e.get("airdate"),
                                      status="not_in_library", files=[]))
        c = dict(key=None, title=card["name"], year=card["year"], tvmaze_id=tid, show=card,
                 seasons=[seasons[k] for k in sorted(seasons)])
    c["watch"] = (tm or {}).get("watch")
    c["tmdb_id"] = (tm or {}).get("tmdb_id")
    return _local_show(c)


@app.get("/api/tmdb/tv/{tid}/resolve")
async def api_tmdb_tv_resolve(tid: int):
    ext = await tmdb.tv_external(tid) or {}
    hit = await tvmaze.lookup(ext.get("tvdb_id"), ext.get("imdb_id"))
    if not hit:
        raise HTTPException(404, "TVmaze doesn't know this show")
    return {"tvmaze_id": hit["id"]}


@app.get("/api/movie/{tid}")
async def api_movie(tid: int):
    m = await tmdb.movie(tid)
    if not m:
        raise HTTPException(404, "movie not found")
    out = badge(m)
    for hit in library.in_library_movie(out.get("title") or "", int(out["year"]) if out.get("year") else None, tid):
        sm = posters.url("movie", hit.get("id"))
        if sm:
            return dict(out, image=sm, image_hd=posters.url("movie", hit["id"], "lg"))
    return out


# ---------------------------------------------------------------- library / missing
def _slim(c):
    seasons = [dict(season=d["season"], aired=d["aired"], have=d["have"], missing=d["missing"],
                    upcoming=d["upcoming"]) for d in c.get("seasons", [])]
    return {k: v for k, v in c.items() if k != "seasons"} | {"seasons": seasons}


@app.get("/api/missing")
async def api_missing(specials: bool = False, refresh: bool = False):
    if refresh or (missing_state["results"] is not None and missing_state["specials"] != specials):
        asyncio.create_task(warm_missing(specials))
        await asyncio.sleep(0.05)
    return dict(state={k: v for k, v in missing_state.items() if k != "results"},
                results=[_slim(c) for c in (missing_state["results"] or [])])


@app.get("/api/library/shows")
async def api_library_shows():
    idx = await asyncio.to_thread(library.get)
    comp = {c["key"]: c for c in (missing_state["results"] or [])}
    out = []
    for sh in idx["shows"].values():
        c = comp.get(sh["key"], {})
        files = [f for fs in sh["eps"].values() for f in fs]
        res = {}
        for f in files:
            res[f.get("res") or "?"] = res.get(f.get("res") or "?", 0) + 1
        out.append(dict(key=sh["key"], title=sh["title"], year=sh["year"], in_plex=sh["plex_id"] is not None,
                        episodes=len(sh["eps"]), folders=sorted(sh["folders"]), tvmaze_id=c.get("tvmaze_id"),
                        image=posters.show_url(sh["key"]) or (c.get("show") or {}).get("image"), missing=c.get("missing"), aired=c.get("aired"),
                        status=c.get("status"), genres=(c.get("show") or {}).get("genres", []),
                        network=(c.get("show") or {}).get("network"), rating=(c.get("show") or {}).get("rating"),
                        size=sum(f.get("size") or 0 for f in files), res=res, warning=c.get("warning"),
                        error=c.get("error")))
    return dict(results=out, stale_plex_files=idx["stale_plex_files"], plex_freshness=idx["plex_freshness"])


@app.get("/api/library/movies")
async def api_library_movies():
    idx = await asyncio.to_thread(library.get)
    return dict(results=[{k: m.get(k) for k in ("title", "year", "file", "res", "codec", "size", "in_plex",
                                                  "duration", "bitrate")} | {"tmdb_id": m["ext"].get("tmdb"),
                                                  "image": posters.url("movie", m.get("id"))}
                         for m in idx["movies"]])


@app.get("/api/library/show")
async def api_library_show(key: str, specials: bool = False):
    idx = await asyncio.to_thread(library.get)
    sh = idx["shows"].get(key)
    if not sh:
        raise HTTPException(404, "not in library")
    c = await library.completeness(sh, specials)
    if c.get("tvmaze_id"):
        c["watch"] = ((await _tmdb_for_tvmaze(await tvmaze.show_full(c["tvmaze_id"]))) or {}).get("watch")
    return _local_show(c)


@app.post("/api/library/map")
async def api_library_map(body: dict):
    """Manually map a library show to a TVmaze id (for shows Plex mis-titled)."""
    key, tid = body.get("key"), int(body.get("tvmaze_id") or 0)
    if not key or tid <= 0:
        raise HTTPException(400, "key and tvmaze_id required")
    await tvmaze.show_full(tid)
    c = store.db()
    c.execute("insert or replace into show_map values (?,?,?,?)", (key, tid, "manual", time.time()))
    c.commit()
    idx = await asyncio.to_thread(library.get)
    for r in missing_state["results"] or []:
        if r["key"] == key and key in idx["shows"]:
            new = await library.completeness(idx["shows"][key], missing_state["specials"])
            r.clear()
            r.update(new)
    return {"ok": True}


@app.post("/api/library/refresh")
async def api_library_refresh():
    library.invalidate()
    await asyncio.to_thread(library.get, 0)
    asyncio.create_task(warm_missing(missing_state["specials"]))
    return {"ok": True}


# ---------------------------------------------------------------- favorites (shared by every device)
@app.get("/api/favorites")
async def fav_list():
    rows = store.db().execute("select * from favorites order by ts desc").fetchall()
    out = [dict(r) | {"data": json.loads(r["data"] or "{}")} for r in rows]
    await asyncio.to_thread(library.get)
    for f in out:
        if f["kind"] == "libshow":
            f["image"] = posters.show_url(f["ref"]) or f["image"]
    return out


@app.post("/api/favorites")
async def fav_add(body: dict):
    kind, ref = body.get("kind"), str(body.get("ref") or "")
    if kind not in ("tv", "movie", "libshow") or not ref:
        raise HTTPException(400, "kind (tv|movie|libshow) and ref required")
    c = store.db()
    c.execute("insert or replace into favorites values (?,?,?,?,?,?,?)",
              (kind, ref, body.get("title"), str(body.get("year") or ""), body.get("image"),
               json.dumps(body.get("data") or {}), time.time()))
    c.commit()
    return {"ok": True}


@app.delete("/api/favorites/{kind}/{ref}")
async def fav_del(kind: str, ref: str):
    c = store.db()
    c.execute("delete from favorites where kind=? and ref=?", (kind, ref))
    c.commit()
    return {"ok": True}


# ---------------------------------------------------------------- images
@app.get("/api/library/poster/{kind}/{pid}")
async def library_poster(kind: str, pid: int, size: str = "sm"):
    f = await asyncio.to_thread(posters.thumbnail, kind, pid, size)
    if not f:
        raise HTTPException(404, "no poster")
    return FileResponse(f, headers={"Cache-Control": "private, max-age=2592000"})


def _local_show(c):
    """A show page you own uses Plex's poster."""
    sm, lg = posters.show_url(c.get("key")), posters.show_url(c.get("key"), "lg")
    return dict(c, show=dict(c.get("show") or {}, image=sm, image_hd=lg)) if sm and lg else c


@app.get("/img")
async def img(u: str):
    host = urlparse(u).hostname or ""
    if host not in IMG_HOSTS or not u.startswith("https://"):
        raise HTTPException(400, "host not allowed")
    ext = Path(urlparse(u).path).suffix.lower() or ".jpg"
    f = IMG_DIR / (hashlib.sha1(u.encode()).hexdigest() + ext)
    if not f.exists():
        try:
            async with httpx.AsyncClient(timeout=20) as c:
                r = await c.get(u)
                r.raise_for_status()
        except httpx.HTTPError as e:
            raise HTTPException(502, f"image fetch failed: {e}")
        f.write_bytes(r.content)
    return FileResponse(f, headers={"Cache-Control": "public, max-age=2592000"})


# ---------------------------------------------------------------- torrent search (torlink) → qBittorrent
@app.get("/api/torrents/search")
async def api_torrent_search(q: str, cat: str = "all", kind: str = "", show: str = "", season: int | None = None,
                             episode: int | None = None, tvmaze: int | None = None, title: str = "",
                             year: int | None = None, tmdb_id: int | None = None, ep_count: int | None = None):
    if not q.strip():
        raise HTTPException(400, "empty query")
    ctx = dict(kind=kind or ("tv" if show or cat == "tv" else "movie" if cat == "movies" else ""),
               show=show, season=season, episode=episode, tvmaze_id=tvmaze, title=title, year=year,
               tmdb_id=tmdb_id, ep_count=ep_count, category=cat if cat in ("movies", "tv") else None)
    await asyncio.to_thread(library.get)
    res = await torrents.search(q, cat, ctx)
    try:
        listed = {t["hash"] for t in await qbit.torrents()}
    except qbit.QbitError:
        listed = set()
    known = {r["hash"]: r["state"] for r in store.db().execute("select hash, state from items")}
    for r in res["results"]:
        r["in_qbit"] = r["hash"] in listed
        r["known"] = known.get(r["hash"])
    return res


@app.post("/api/torrents/add")
async def api_torrent_add(body: dict):
    magnet = (body.get("magnet") or "").strip()
    cat = body.get("category")
    if not magnet.startswith("magnet:?"):
        raise HTTPException(400, "not a magnet link")
    if cat not in ("movies", "tv"):
        raise HTTPException(400, "category must be movies or tv")
    h = torrents.magnet_hash(magnet)
    if not h:
        raise HTTPException(400, "magnet has no btih info hash")
    if await qbit.torrents(hashes=h):
        raise HTTPException(409, "already in qBittorrent")
    it = body.get("intent") or {}
    c = store.db()
    c.execute("""insert or replace into intents (hash, kind, category, title, year, show, season, episode,
                 tvmaze_id, tmdb_id, torrent_name, magnet, ts) values (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (h, it.get("kind"), cat, it.get("title"), it.get("year"), it.get("show"), it.get("season"),
               it.get("episode"), it.get("tvmaze_id"), it.get("tmdb_id"), body.get("name"), magnet, time.time()))
    c.commit()
    await qbit.add(magnet, cat, h)
    store.kv_set(f"replace:{h}", body.get("replace") is True)   # you acknowledged replacing the old copy
    c.execute("""insert into items (hash, name, category, source, state, updated_ts) values (?,?,?,?,?,?)
                 on conflict(hash) do update set state='downloading', category=excluded.category,
                 updated_ts=excluded.updated_ts, finished_ts=null, plan=null, filed_to=null, note=null,
                 content_path=null""", (h, body.get("name") or h, cat, "dash", "downloading", time.time()))
    c.commit()
    return dict(ok=True, hash=h)


def _intent(h):
    r = store.db().execute("select * from intents where hash=?", (h,)).fetchone()
    return dict(r) if r else None


@app.get("/api/qb/torrents")
async def api_qb_torrents():
    keep = ("hash", "name", "progress", "dlspeed", "upspeed", "eta", "num_seeds", "num_leechs", "num_complete",
            "num_incomplete", "state", "category", "size", "total_size", "tags", "added_on", "save_path",
            "content_path", "amount_left", "downloaded", "ratio")
    lst = await qbit.torrents()
    out = []
    for t in sorted(lst, key=lambda t: -t.get("added_on", 0)):
        d = {k: t.get(k) for k in keep}
        d["intent"] = _intent(t["hash"])
        d["blocked"] = qbit.blocked.get(t["hash"])
        out.append(d)
    tr = await qbit.get("/transfer/info")
    return dict(torrents=out, transfer=tr)


@app.post("/api/qb/control")
async def api_qb_control(body: dict):
    action, hashes = body.get("action"), body.get("hashes") or []
    if not hashes or not all(isinstance(h, str) and len(h) == 40 for h in hashes):
        raise HTTPException(400, "hashes required")
    extra = {}
    if action == "category":
        if body.get("category") not in ("movies", "tv", ""):
            raise HTTPException(400, "category must be movies, tv or empty")
        extra["category"] = body["category"]
        store.db().execute("update intents set category=? where hash in (%s)" % ",".join("?" * len(hashes)),
                           (body["category"], *hashes))
        store.db().commit()
    if action == "delete":
        files = bool(body.get("delete_files"))
        if files and body.get("confirm") != "delete files":
            raise HTTPException(400, "deleting files needs confirm='delete files'")
        extra["deleteFiles"] = "true" if files else "false"
        qbit.mark_deleted(hashes)
    if action == "resume" and any(h in qbit.blocked for h in hashes):
        raise HTTPException(409, next(qbit.blocked[h] for h in hashes if h in qbit.blocked))
    if action == "pause":
        for h in hashes:
            store.kv_set(f"hold:{h}", False)      # you paused it: don't start it once its files are checked
    await qbit.control(action, hashes, **extra)
    return dict(ok=True)


@app.get("/api/qb/settings")
async def api_qb_settings():
    return await qbit.settings()


@app.post("/api/qb/speed")
async def api_qb_speed(body: dict):
    prefs = {}
    for k in qbit.SPEED_KEYS:
        if k in body:
            v = int(body[k])
            if v < 0:
                raise HTTPException(400, f"{k} must be >= 0 (0 = unlimited)")
            prefs[k] = v
    if not prefs:
        raise HTTPException(400, "nothing to set")
    await qbit.set_preferences(prefs)
    return await qbit.settings()


@app.post("/api/qb/altmode")
async def api_qb_altmode():
    await qbit.post("/transfer/toggleSpeedLimitsMode")
    return await qbit.settings()


@app.post("/api/qb/interface")
async def api_qb_interface(body: dict):
    """Bind qBittorrent to one network interface (VPN). Only on an explicit, confirmed click."""
    if body.get("confirm") is not True:
        raise HTTPException(400, "changing the network interface needs confirm=true")
    iface = body.get("interface", "")
    cur = await qbit.settings()
    if iface and iface not in cur["interfaces"]:
        raise HTTPException(400, f"unknown interface {iface!r}")
    await qbit.set_preferences({"current_network_interface": iface, "current_interface_address": ""})
    return await qbit.settings()


@app.get("/api/history")
async def api_history(limit: int = 200):
    rows = store.db().execute("select * from items where state != 'downloading' order by "
                              "coalesce(finished_ts, updated_ts) desc limit ?", (limit,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d.pop("plan", None)
        d["intent"] = _intent(d["hash"])
        d["exists"] = bool(d.get("content_path")) and os.path.exists(d["content_path"])
        out.append(d)
    return out


@app.get("/api/library/have")
async def api_library_have(kind: str, title: str = "", year: int | None = None, tmdb_id: int | None = None,
                           show: str = "", tvmaze: int | None = None, season: int | None = None,
                           episode: int | None = None):
    await asyncio.to_thread(library.get)
    q = dict(kind="movie" if kind == "movie" else "episode" if episode is not None else "season",
             title=title or show, year=year, season=season, episode=episode, res="")
    return torrents.have_for(q, dict(kind="movie" if kind == "movie" else "tv", title=title, year=year,
                                     tmdb_id=tmdb_id, show=show, tvmaze_id=tvmaze, season=season, episode=episode))


# ---------------------------------------------------------------- auto-file pipeline
@app.get("/api/pipeline")
async def api_pipeline():
    try:
        hook = await pipeline.hook_status()
    except qbit.QbitError as e:
        hook = dict(error=str(e))
    counts = {r[0]: r[1] for r in store.db().execute("select state, count(*) from items group by state")}
    return dict(worker=pipeline.state, hook=hook, counts=counts, auto_apply=pipeline.AUTO_APPLY,
                stable_seconds=pipeline.STABLE_SECS)


@app.post("/api/pipeline/hook")
async def api_pipeline_hook(body: dict):
    if body.get("confirm") is not True:
        raise HTTPException(400, "needs confirm=true")
    return await pipeline.install_hook()


@app.get("/api/items/{h}")
async def api_item(h: str):
    it = pipeline.item(h)
    if not it:
        raise HTTPException(404, "unknown item")
    it["plan"] = json.loads(it["plan"]) if it.get("plan") else None
    it["intent"] = pipeline.intent(h)
    it["actions"] = pipeline.actions(h)
    return it


@app.post("/api/items/{h}/undo")
async def api_item_undo(h: str):
    it = pipeline.item(h)
    if not it or it["state"] not in ("filed", "review", "failed"):
        raise HTTPException(400, "only filed items can be undone")
    try:
        return await asyncio.to_thread(pipeline.undo, h)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/items/{h}/retry")
async def api_item_retry(h: str):
    it = pipeline.item(h)
    if not it or it["state"] not in ("review", "failed", "undone", "skipped"):
        raise HTTPException(400, "only review, failed, skipped or undone items can be retried")
    pipeline._set(h, state="finished", note="retry requested")
    return dict(ok=True)


@app.get("/api/review")
async def api_review():
    rows = store.db().execute("select * from items where state in ('review','failed') order by "
                              "coalesce(finished_ts, updated_ts) desc").fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["plan"] = json.loads(d["plan"]) if d.get("plan") else None
        d["intent"] = pipeline.intent(d["hash"])
        out.append(d)
    return out


def _review_call(fn):
    async def run(h, body):
        try:
            return await fn(h, body)
        except ValueError as e:
            raise HTTPException(400, str(e))
    return run


@app.post("/api/items/{h}/preview")
async def api_item_preview(h: str, body: dict):
    return await _review_call(pipeline.preview)(h, body)


@app.post("/api/items/{h}/apply")
async def api_item_apply(h: str, body: dict):
    it = pipeline.item(h)
    if not it or it["state"] not in ("review", "failed", "undone", "skipped"):
        raise HTTPException(400, "only items waiting for review can be applied here")
    return await _review_call(pipeline.apply_reviewed)(h, body)


@app.post("/api/items/{h}/skip")
async def api_item_skip(h: str):
    try:
        pipeline.skip(h)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return dict(ok=True)


# ---------------------------------------------------------------- organizer panel
_org_task = {"t": None}


@app.get("/api/organizer")
async def api_organizer():
    return await asyncio.to_thread(organizer.summary)


@app.get("/api/organizer/decisions")
async def api_org_decisions():
    return await asyncio.to_thread(organizer.decisions)


@app.post("/api/organizer/decisions/dismiss")
async def api_org_dismiss(body: dict):
    organizer.dismiss([str(x) for x in body.get("paths", [])], bool(body.get("on", True)))
    return dict(ok=True)


@app.post("/api/organizer/decisions/delete")
async def api_org_delete(body: dict):
    paths = [str(x) for x in body.get("paths", [])]
    if body.get("confirm") != f"delete {len(paths)} files":
        raise HTTPException(400, f'confirm with "delete {len(paths)} files"')
    if organizer.state["running"]:
        raise HTTPException(409, "the organizer is running; try again when it's done")
    if not library.mounted():
        raise HTTPException(409, "the media drive is not mounted")
    try:
        return await organizer.delete_files(paths)
    except RuntimeError as e:
        raise HTTPException(409, str(e))


@app.post("/api/organizer/plan")
async def api_organizer_plan(body: dict):
    if organizer.state["running"]:
        raise HTTPException(409, "the organizer is already running")
    _org_task["t"] = asyncio.create_task(organizer.run_plan(bool(body.get("force"))))
    return dict(started=True)


@app.post("/api/organizer/apply")
async def api_organizer_apply(body: dict):
    if organizer.state["running"]:
        raise HTTPException(409, "the organizer is already running")
    p = await asyncio.to_thread(organizer.read_plan)
    if not p:
        raise HTTPException(400, "no plan")
    import collections
    counts = dict(collections.Counter(r["action"] for r in p["rows"]))
    if body.get("counts") != counts or abs(float(body.get("mtime", 0)) - p["mtime"]) > 1e-3:
        raise HTTPException(409, "the plan changed since you looked at it; review it again")
    if organizer.pipeline_conflicts(p["rows"]) and not body.get("conflicts_ok"):
        raise HTTPException(400, "the plan touches downloads the pipeline hasn't filed yet")

    async def go():
        try:
            await organizer.run_apply(body)
        except RuntimeError as e:
            organizer.state.update(running=None, rc=-1, log=organizer.state["log"] + f"\nrefused: {e}\n")
    _org_task["t"] = asyncio.create_task(go())
    return dict(started=True)


# ---------------------------------------------------------------- upgrades (everything below a resolution)
@app.get("/api/upgrades")
async def api_upgrades(below: str = "1080p"):
    if below not in upgrades.RANK:
        raise HTTPException(400, "below must be one of 4K, 1080p, 720p, 576p, SD")
    await asyncio.to_thread(library.get)
    upgrades.start_probe()
    return await asyncio.to_thread(upgrades.report, below)


@app.post("/api/upgrades/dismiss")
async def api_upgrades_dismiss(body: dict):
    ref = body.get("ref") or ""
    if not ref.startswith(("movie:", "show:")):
        raise HTTPException(400, "bad ref")
    upgrades.set_dismissed(ref, bool(body.get("on", True)))
    return dict(ok=True)


# ---------------------------------------------------------------- SPA (built React app)
@app.get("/{path:path}")
async def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404)
    f = (DIST / path).resolve()
    if path and f.is_file() and f.is_relative_to(DIST):
        cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        return FileResponse(f, headers={"Cache-Control": cache})
    if not (DIST / "index.html").exists():
        return Response("Frontend not built: run ./start.sh (it builds frontend/ with npm)", status_code=503)
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})


# ---------------------------------------------------------------- entry
_nets = {"ts": 0.0, "v": []}


def lan_nets():
    """The wifi/ethernet subnets this computer is on (e.g. 192.168.1.0/24), re-read every 30 s."""
    if time.time() - _nets["ts"] > 30:
        out = []
        try:
            res = subprocess.run(["ip", "-4", "-o", "addr", "show", "up"], capture_output=True, text=True, timeout=3)
            for line in res.stdout.splitlines():
                parts = line.split()
                dev, cidr = parts[1], parts[3]
                if dev.startswith(("wl", "en", "eth")) and ipaddress.ip_interface(cidr).ip.is_private:
                    out.append(ipaddress.ip_interface(cidr).network)
        except Exception:
            pass
        _nets.update(ts=time.time(), v=out)
    return _nets["v"]


def _from_lan(request):
    """A device on the home wifi/ethernet (not docker, Tailscale or the VPN), when [server] trust_lan is on."""
    if not CFG["server"].get("trust_lan"):
        return False
    try:
        ip = ipaddress.ip_address(request.client.host)
    except Exception:
        return False
    return any(ip in n for n in lan_nets())


def lan_ips():
    """IPv4 addresses on wifi/ethernet interfaces (no docker/VPN/tailscale)."""
    out = []
    try:
        res = subprocess.run(["ip", "-4", "-o", "addr", "show", "up"], capture_output=True, text=True, timeout=3)
        for line in res.stdout.splitlines():
            parts = line.split()
            dev, addr = parts[1], parts[3].split("/")[0]
            if dev.startswith(("wl", "en", "eth")) and ipaddress.ip_address(addr).is_private:
                out.append(addr)
    except Exception:
        pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true",
                    help="listen on every interface (0.0.0.0); anything not from this computer needs the token")
    ap.add_argument("--lan", action="store_true", help="also listen on this machine's wifi/ethernet IP")
    ap.add_argument("--host", action="append", default=[], help="also listen on this IP (repeatable)")
    ap.add_argument("--port", type=int, default=CFG["server"]["port"])
    a = ap.parse_args()
    if a.all:
        if len(CFG["server"]["auth_token"]) < 16:
            sys.exit(f"set [server] auth_token (16+ chars) in {config.CONFIG_FILE} before listening on all interfaces")
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("0.0.0.0", a.port))
        except OSError as e:
            sys.exit(f"can't listen on 0.0.0.0:{a.port}: {e}")
        SERVER.update(port=a.port, all=True)
        print(f"media-dashboard: http://127.0.0.1:{a.port} (listening on all interfaces; "
              f"{'wifi devices trusted' if CFG['server'].get('trust_lan') else 'token required off-machine'})",
              flush=True)
        for u in phone_urls():
            print(f"  phone: {u}/?token=<see Settings page or config.toml>", flush=True)
        import uvicorn
        uvicorn.Server(uvicorn.Config(app, log_level="warning", proxy_headers=False)).run(sockets=[s])
        return
    lan = []
    if a.lan:
        for _ in range(30):            # at boot the wifi may not have an address yet
            lan = lan_ips()
            if lan:
                break
            time.sleep(2)
        if not lan:
            print("no wifi/ethernet address found; listening on 127.0.0.1 only", file=sys.stderr, flush=True)
    hosts = ["127.0.0.1"] + a.host + lan
    for h in hosts:
        try:
            ip = ipaddress.ip_address(h)
        except ValueError:
            sys.exit(f"--host must be an IP address, got {h!r}")
        if ip.is_unspecified:
            sys.exit("use --all to listen on every interface")
    hosts = list(dict.fromkeys(hosts))
    if len(hosts) > 1 and len(CFG["server"]["auth_token"]) < 16:
        sys.exit(f"set [server] auth_token (16+ chars) in {config.CONFIG_FILE} before listening beyond localhost")
    socks = []
    for h in hosts:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((h, a.port))
        except OSError as e:
            sys.exit(f"can't listen on {h}:{a.port}: {e}")
        socks.append(s)
    SERVER.update(port=a.port, lan_urls=[f"http://{h}:{a.port}" for h in hosts if h != "127.0.0.1"])
    print(f"media-dashboard: http://127.0.0.1:{a.port}", flush=True)
    for u in SERVER["lan_urls"]:
        print(f"  phone (same wifi): {u}/?token=<see Settings page or config.toml>", flush=True)
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", proxy_headers=False))
    server.run(sockets=socks)


if __name__ == "__main__":
    main()
