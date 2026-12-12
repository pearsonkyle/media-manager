// Static demo (npm run build:demo): no backend. Answers the dashboard's API from
//  1. a recorded snapshot (demo-data/*.json, made by scripts/demo_snapshot.py; no library data in it),
//  2. public APIs that allow browser requests: TVmaze (shows), AniList (anime), EZTV (TV torrents),
//  3. the browser's localStorage (favorites).
// Everything that needs your own computer (library, downloads, organizer...) throws a LocalOnly error.
import { LocalOnly } from "./demo";

const files = import.meta.glob("../demo-data/*.json");
const fileFor = (k) => files[`../demo-data/${k}.json`];

// Same as key() in scripts/demo_snapshot.py
export function keyOf(path, params) {
  const q = [...params.entries()].filter(([, v]) => v !== "").sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
    .map(([k, v]) => `${k}=${v}`).join("&");
  return (path.replace(/^\/api\//, "") + (q ? `?${q}` : "")).replace(/[^A-Za-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 150);
}

async function snapshot(path, params) {
  const tries = [params];
  const keep = (names) => new URLSearchParams([...params.entries()].filter(([k]) => names.includes(k)));
  tries.push(keep(["service", "media", "window", "tab", "english", "view", "sort", "page", "q", "cat", "wide"]));
  tries.push(keep(["service", "media", "window", "tab", "view", "q", "cat"]));
  for (const p of tries) {
    const f = fileFor(keyOf(path, p));
    if (f) return (await f()).default;
  }
  return undefined;
}

// ---------------------------------------------------------------- favorites (this browser only)
const FAV = "md-demo-favorites";
const favs = () => JSON.parse(localStorage.getItem(FAV) || "[]");
const saveFavs = (l) => localStorage.setItem(FAV, JSON.stringify(l));

// ---------------------------------------------------------------- TVmaze
async function tvmaze(path) {
  const r = await fetch(`https://api.tvmaze.com${path}`);
  if (!r.ok) throw new Error(`TVmaze: ${r.status}`);
  return r.json();
}

function tvCard(s) {
  const img = s.image || {};
  return {
    kind: "tv", id: s.id, tvmaze_id: s.id, title: s.name, name: s.name, year: (s.premiered || "").slice(0, 4),
    rating: s.rating?.average ?? null, genres: s.genres || [], network: s.network?.name || s.webChannel?.name || "",
    status: s.status, weight: s.weight || 0, image: img.medium, image_hd: img.original, type: s.type,
    language: s.language, premiered: s.premiered, summary: s.summary, in_library: false,
  };
}

async function tvshow(id) {
  const full = await tvmaze(`/shows/${id}?embed=episodes`);
  const card = tvCard(full);
  const seasons = {};
  for (const e of full._embedded?.episodes || []) {
    if (e.number == null) continue;
    const d = (seasons[e.season] ||= { season: e.season, episodes: [], aired: 0, have: 0, missing: [], upcoming: 0 });
    d.episodes.push({ number: e.number, name: e.name, airdate: e.airdate, status: "not_in_library", files: [] });
  }
  return { key: null, title: card.name, year: card.year, tvmaze_id: id, show: card,
    seasons: Object.keys(seasons).map(Number).sort((a, b) => a - b).map((k) => seasons[k]), watch: null, tmdb_id: null };
}

// ---------------------------------------------------------------- AniList (ported from app/anilist.py)
const FIELDS = `id idMal siteUrl title { romaji english native } format status episodes duration season seasonYear
  startDate { year month day } averageScore popularity genres coverImage { extraLarge large color } bannerImage
  nextAiringEpisode { episode airingAt } studios(isMain: true) { nodes { name } }`;
const DETAIL = `${FIELDS} description(asHtml: false) synonyms source(version: 3) countryOfOrigin
  externalLinks { site type url color icon language } trailer { id site }
  relations { edges { relationType(version: 2) node { id title { romaji english } format type seasonYear coverImage { large } } } }`;
const FORMATS = { tv: ["TV", "TV_SHORT", "ONA"], movie: ["MOVIE"], all: ["TV", "TV_SHORT", "ONA", "MOVIE", "OVA", "SPECIAL"] };
const SEASONS = ["WINTER", "SPRING", "SUMMER", "FALL"];
const LIST_Q = `query ($page: Int, $sort: [MediaSort], $season: MediaSeason, $year: Int, $formats: [MediaFormat],
  $genre: String, $search: String, $minVotes: Int) {
  Page(page: $page, perPage: 30) { pageInfo { hasNextPage lastPage }
    media(type: ANIME, isAdult: false, sort: $sort, season: $season, seasonYear: $year, format_in: $formats,
          genre: $genre, search: $search, averageScore_greater: $minVotes) { ${FIELDS} } } }`;
const SCHED_Q = `query ($page: Int, $from: Int, $to: Int) {
  Page(page: $page, perPage: 50) { pageInfo { hasNextPage }
    airingSchedules(airingAt_greater: $from, airingAt_lesser: $to, sort: TIME) { episode airingAt
      media { isAdult countryOfOrigin ${FIELDS} } } } }`;
const DETAIL_Q = `query ($id: Int) { Media(id: $id, type: ANIME) { ${DETAIL} } }`;

async function anilist(query, variables) {
  const key = `md-al:${JSON.stringify([query.length, variables])}`;
  const hit = JSON.parse(sessionStorage.getItem(key) || "null");
  if (hit && Date.now() - hit.ts < 30 * 60_000) return hit.data;
  const r = await fetch("https://graphql.anilist.co", {
    method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ query, variables }),
  });
  const body = await r.json().catch(() => ({}));
  if (r.status === 429) throw new Error("AniList is busy (rate limit). Try again in a minute.");
  if (!r.ok || body.errors) throw new Error(`AniList: ${body.errors?.[0]?.message || r.status}`);
  try { sessionStorage.setItem(key, JSON.stringify({ ts: Date.now(), data: body.data })); } catch { /* full */ }
  return body.data;
}

const titleOf = (m) => m.title?.english || m.title?.romaji || m.title?.native || "?";
const titleCase = (s) => (s || "").replace(/_/g, " ").toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());

function alCard(m) {
  const nxt = m.nextAiringEpisode;
  const studios = (m.studios?.nodes || []).map((s) => s.name);
  const fmt = (m.format || "").replace(/_/g, " ");
  return {
    kind: m.format === "MOVIE" ? "movie" : "tv", source: "anilist", id: `al${m.id}`, anilist_id: m.id, mal_id: m.idMal,
    title: titleOf(m), romaji: m.title?.romaji, year: String(m.seasonYear || m.startDate?.year || ""),
    rating: m.averageScore ? Math.round(m.averageScore) / 10 : null, genres: m.genres || [],
    image: m.coverImage?.extraLarge || m.coverImage?.large, color: m.coverImage?.color,
    network: [fmt, studios[0]].filter(Boolean).join(" · "), status: titleCase(m.status), episodes: m.episodes,
    next_episode: nxt?.episode ?? null, next_airing: nxt?.airingAt ?? null, popularity: m.popularity, url: m.siteUrl,
    in_library: false,
  };
}

function seasonNow(offset = 0) {
  const d = new Date();
  const i = Math.floor(d.getMonth() / 3) + offset;
  return [SEASONS[i % 4], d.getFullYear() + Math.floor(i / 4)];
}

async function alBrowse(p) {
  const view = p.get("view") || "trending", media = p.get("media") || "tv", search = (p.get("q") || "").trim();
  const v = { page: Number(p.get("page") || 1), formats: FORMATS[media] || FORMATS.tv };
  if (p.get("genre")) v.genre = p.get("genre");
  let label = null;
  if (search) Object.assign(v, { search, sort: ["SEARCH_MATCH", "POPULARITY_DESC"], formats: FORMATS.all });
  else if (view === "trending") v.sort = ["TRENDING_DESC", "POPULARITY_DESC"];
  else if (view === "season" || view === "next") {
    const [s, y] = seasonNow(view === "season" ? 0 : 1);
    Object.assign(v, { season: s, year: y, sort: ["POPULARITY_DESC"] });
    label = `${titleCase(s)} ${y}`;
  } else if (view === "top") Object.assign(v, { sort: ["SCORE_DESC"], minVotes: 60 });
  else v.sort = ["POPULARITY_DESC"];
  const d = (await anilist(LIST_Q, v)).Page;
  return { results: d.media.map(alCard), page: v.page, pages: d.pageInfo.lastPage || 1, has_next: d.pageInfo.hasNextPage, season: label };
}

async function alSchedule() {
  const now = Math.floor(Date.now() / 3_600_000) * 3600;
  const out = [];
  for (let page = 1; page <= 4; page++) {
    const d = (await anilist(SCHED_Q, { page, from: now - 3600, to: now + 7 * 86400 })).Page;
    for (const s of d.airingSchedules) {
      const m = s.media;
      if (m.isAdult || !["JP", null, undefined].includes(m.countryOfOrigin)) continue;
      out.push({ ...alCard(m), airing_at: s.airingAt, airing_episode: s.episode, id: `al${m.id}-${s.episode}` });
    }
    if (!d.pageInfo.hasNextPage) break;
  }
  return { results: out, now: Math.floor(Date.now() / 1000) };
}

const norm = (s) => (s || "").toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "");

async function alDetail(id) {
  const m = (await anilist(DETAIL_Q, { id: Number(id) })).Media;
  const links = m.externalLinks || [];
  const c = {
    ...alCard(m), description: m.description || "", banner: m.bannerImage, synonyms: m.synonyms || [],
    source_material: titleCase(m.source), duration: m.duration, country: m.countryOfOrigin,
    studios: (m.studios?.nodes || []).map((s) => s.name),
    streaming: links.filter((l) => l.type === "STREAMING").map((l) => ({ site: l.site, url: l.url, color: l.color, language: l.language })),
    links: links.filter((l) => l.type === "INFO").map((l) => ({ site: l.site, url: l.url })),
    trailer: m.trailer?.site === "youtube" ? `https://www.youtube.com/watch?v=${m.trailer.id}` : null,
    native: m.title?.native,
    relations: (m.relations?.edges || []).filter((e) => e.node.type === "ANIME").map((e) => ({
      type: titleCase(e.relationType), id: e.node.id, title: titleOf(e.node), format: (e.node.format || "").replace(/_/g, " "),
      year: e.node.seasonYear, image: e.node.coverImage?.large,
    })),
  };
  c.match = null;
  if (c.kind === "tv") {      // the same show on TVmaze, for the episode list
    try {
      for (const name of [c.title, c.romaji].filter(Boolean)) {
        const hits = await tvmaze(`/search/shows?q=${encodeURIComponent(name)}`);
        const hit = hits.map((h) => h.show).find((s) => [c.title, c.romaji].some((n) => norm(n) === norm(s.name))
          && Math.abs(Number((s.premiered || "0").slice(0, 4)) - Number(c.year || 0)) <= 1);
        if (hit) { c.match = { kind: "tv", tvmaze_id: hit.id, title: hit.name }; break; }
      }
    } catch { /* optional */ }
  }
  return c;
}

// ---------------------------------------------------------------- router
const LOCAL = [
  [/^\/api\/(library|missing|upgrades)/, "Your library"], [/^\/api\/(qb|history|items|review|pipeline\/hook)/, "Downloading"],
  [/^\/api\/organizer/, "The organizer"], [/^\/api\/torrents\/add/, "Sending to qBittorrent"],
  [/^\/api\/nlsearch/, "Ask AI"], [/^\/api\/access/, "Phone access"],
];

// ---------------------------------------------------------------- EZTV (live TV torrents)
// EZTV is the one torrent source that allows browser requests. It has no text search, only an IMDb
// id lookup, so the show comes from TVmaze first (same as torlink, which matches EZTV's own feed).
const SXE = /\bS(\d{1,4})(?:[ ._-]?E(\d{1,4}))?\b/i;
const HDR = /\b(HDR10\+?|HDR|DV|DoVi|Dolby[ ._-]?Vision)\b/i;
const LOW = /\b(cam|camrip|hdcam|ts|hdts|telesync|tc|telecine)\b/i;
const W = { res: { "2160p": 10, "1080p": 30, "720p": 15 }, codec: { x265: 10, x264: 8 }, source: { "Blu-ray": 10, Web: 10, HDTV: 3 } };   // = [bestfit] defaults
const showKey = (t) => (t || "").toLowerCase().replace(/\(.*?\)/g, "").replace(/&/g, "and").replace(/^the\s+/, "").replace(/[^a-z0-9]+/g, "");

function quality(name) {
  const n = name.replace(/[._]/g, " ");
  const m = n.match(SXE), hdr = n.match(HDR), res = (n.match(/\b(2160p|1080p|720p|576p|540p|480p)\b/i)?.[1] || (/\b4k\b/i.test(n) ? "2160p" : "")).toLowerCase();
  const season = m ? +m[1] : null, episode = m?.[2] ? +m[2] : null;
  return {
    res, season, episode, kind: episode != null ? "episode" : season != null ? "season" : "tv",
    codec: /x265|h ?265|hevc/i.test(n) ? "x265" : /x264|h ?264|avc/i.test(n) ? "x264" : "",
    source: /blu-?ray|bdrip|brrip/i.test(n) ? "Blu-ray" : /web-?dl|webrip|\bweb\b|amzn|dsnp|hmax/i.test(n) ? "Web" : /hdtv/i.test(n) ? "HDTV" : "",
    hdr: hdr ? hdr[1].toUpperCase().replace(/DOLBY[ -]?VISION/, "DV") : "", low: LOW.test(n.replace(/-/g, " ")), complete: /\bcomplete\b/i.test(n),
  };
}

function score(r) {   // app/torrents.py score(), default weights
  const q = r.q, seeds = r.seeders || 0;
  let s = (W.res[q.res] || 0) + (W.codec[q.codec] || 0) + (W.source[q.source] || 0) + (q.low ? -100 : 0) + 6 * Math.log10(seeds + 1) + (seeds ? 0 : -40);
  const gb = r.size / 1e9, [lo, hi] = [0.3, 3];
  if (q.kind === "episode" && gb > 0 && (gb < lo || gb > hi)) s -= 15 * Math.min(2, Math.abs(Math.log2(gb / (gb < lo ? lo : hi))));
  return Math.round(s * 10) / 10;
}

async function eztvPage(imdb, page) {
  const r = await fetch(`https://eztvx.to/api/get-torrents?imdb_id=${imdb}&limit=100&page=${page}`);
  if (!r.ok) throw new Error(`EZTV returned ${r.status}`);
  return r.json();
}

async function eztvSearch(p) {
  const query = (p.get("q") || "").trim(), base = { query, category: p.get("cat"), demo: true, live: true };
  const title = (p.get("show") || query.split(SXE)[0]).replace(/\b(19|20)\d\d\s*$/, "").trim();
  const sxe = query.match(SXE), season = p.get("season") ? +p.get("season") : sxe ? +sxe[1] : null;
  const episode = p.get("episode") ? +p.get("episode") : sxe?.[2] ? +sxe[2] : null;
  let show;
  try {
    show = p.get("tvmaze") ? await tvmaze(`/shows/${p.get("tvmaze")}`) : await tvmaze(`/singlesearch/shows?q=${encodeURIComponent(title)}`);
  } catch { show = null; }   // TVmaze answers 404 when nothing matches
  if (!show || (!p.get("tvmaze") && showKey(show.name) !== showKey(title)) || !show.externals?.imdb)
    return { ...base, sources: { eztv: { ok: true, count: 0 } }, results: [], show: null };
  const imdb = show.externals.imdb.replace(/^tt/, "");
  let rows = [];
  try {
    const first = await eztvPage(imdb, 1);
    const pages = Math.min(5, Math.ceil((first.torrents_count || 0) / 100));
    rows = [first, ...(await Promise.all(Array.from({ length: Math.max(0, pages - 1) }, (_, i) => eztvPage(imdb, i + 2).catch(() => ({})))))]
      .flatMap((d) => d.torrents || []);
  } catch (e) {
    return { ...base, sources: { eztv: { ok: false, error: String(e.message || e) } }, results: [], show: show.name };
  }
  const seen = new Set(), results = [];
  for (const t of rows) {
    const hash = (t.hash || "").toLowerCase(), name = t.title || t.filename || "";
    if (!hash || seen.has(hash) || !t.magnet_url) continue;
    seen.add(hash);
    const q = quality(name);
    if (q.season == null && +t.season) { q.season = +t.season; q.episode = +t.episode || null; q.kind = q.episode ? "episode" : "season"; }
    if (season != null && q.season !== season) continue;                         // "Show S02" / "Show S02E05"
    if (episode != null && q.episode != null && q.episode !== episode) continue;   // keep that season's packs
    const r = { hash, name, size: +t.size_bytes || 0, seeders: t.seeds || 0, leechers: t.peers || 0, source: "eztv",
      magnet: t.magnet_url, added: t.date_released_unix, q, related: true, category: "tv" };
    r.score = score(r);
    results.push(r);
  }
  return { ...base, sources: { eztv: { ok: true, count: results.length } }, results, show: show.name };
}

export async function demoApi(url, opts = {}) {
  const u = new URL(url, "https://demo.invalid");
  const path = u.pathname, p = u.searchParams, method = (opts.method || "GET").toUpperCase();
  const body = typeof opts.body === "string" ? JSON.parse(opts.body) : opts.body;

  if (path === "/api/favorites") {
    if (method === "POST") {
      const l = favs().filter((f) => !(f.kind === body.kind && f.ref === body.ref));
      saveFavs([{ kind: body.kind, ref: body.ref, title: body.title, year: body.year, image: body.image, data: body.data || {}, ts: Date.now() / 1000 }, ...l]);
      return { ok: true };
    }
    return favs();
  }
  if (path.startsWith("/api/favorites/") && method === "DELETE") {
    const [, , , kind, ref] = path.split("/");
    saveFavs(favs().filter((f) => !(f.kind === kind && f.ref === decodeURIComponent(ref))));
    return { ok: true };
  }
  if (path === "/api/status") {
    return { demo: true, plex: { ok: false }, qbittorrent: { ok: false }, drive: { mounted: false }, llm: [], tmdb: true, index: {} };
  }
  if (path === "/api/pipeline") return { counts: {}, items: [], skip_junk: true, demo: true };
  for (const [re, what] of LOCAL) if (re.test(path)) throw new LocalOnly(what);

  const snap = await snapshot(path, p);
  if (snap !== undefined) return snap;

  if (path === "/api/search") {
    const q = p.get("q") || "";
    return { results: (await tvmaze(`/search/shows?q=${encodeURIComponent(q)}`)).map((h) => tvCard(h.show)), demo_note: "Shows only in the demo" };
  }
  if (path.startsWith("/api/tvshow/")) return tvshow(Number(path.split("/")[3]));
  if (path === "/api/anilist/schedule") return alSchedule();
  if (path === "/api/anilist") return alBrowse(p);
  if (path.startsWith("/api/anilist/")) return alDetail(path.split("/")[3]);
  if (path === "/api/torrents/search") {
    if (["tv", "all"].includes(p.get("cat") || "all")) return eztvSearch(p);
    return { query: p.get("q"), category: p.get("cat"), sources: {}, results: [], demo: true };
  }
  if (path.startsWith("/api/movie/") || path.startsWith("/api/tmdb/")) throw new LocalOnly("Details for this title");
  if (path.startsWith("/api/discover/")) return { results: [], demo: true };
  throw new LocalOnly();
}
