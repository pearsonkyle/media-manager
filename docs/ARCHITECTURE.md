# Architecture

One Python process (FastAPI + uvicorn) serving a React + Vite + Tailwind SPA (`frontend/`, built to `frontend/dist`).
`./start.sh` listens on all interfaces. Loopback is trusted; with `trust_lan` the wifi/ethernet subnets are too;
anything else needs the token from config.toml (the QR link sets a cookie).
State: `~/.local/share/media-dashboard/dashboard.db` (SQLite). Config: `~/.config/media-dashboard/config.toml`.
The organizer ships in `organizer/` and is imported as a module: `import organize as O, llm` (paths via env vars set
from config.toml).

## Layout
```
app/config.py     config.toml + defaults, paths
app/store.py      SQLite: kv, show_map, intents, items (pipeline state), actions (journal)
app/plex.py       copy library.db(+wal/shm) to a temp dir when it changes; shows/episodes/movies + quality
app/tvmaze.py     async client, ~18 req/10 s limiter, disk cache (shows/episodes 1 day, schedules 1 h)
app/tmdb.py       TMDB (read token in config.toml): trending, movies, per-streaming-service discover, watch providers
app/library.py    "what I have" = Plex DB ∪ disk scan of TV Shows (Plex misses e.g. Looney Tunes);
                  show → TVmaze id via Plex tvdb/imdb tags, else name+year; completeness per season
app/discover.py   trending: airing today (web + US schedules), popular/top-rated/new from the /shows index
app/sniff.py      are these bytes really a video / subtitle, without signs of malware? (checked before filing)
app/checker/      its rules, a pinned copy of magika-safety. Update with scripts/update_checker.py, don't edit
app/simkl.py      trending this month (TMDB only has day and week): Simkl's daily list of TMDB ids
app/nlsearch.py   LLM → TVmaze queries/filters → LLM ranks *only real ids* (thread + timeout)
app/torrents.py   torlink `search` subprocess, quality parse (O.G, O.LOW_SOURCE), best-fit score, library check
app/qbit.py       qBittorrent Web API client (localhost, no login) + completion watcher (items table)
app/filing.py     per-item plan/apply/undo (pure: roots + lookups passed in; organizer helpers + row/journal formats)
app/pipeline.py   hook install, finished.jsonl ingest, stable wait, identify (intent > name+TMDB/TVmaze > LLM proposal), worker
hooks/qb-finished.sh   appends one JSON line to finished.jsonl; never fails
app/organizer.py  runs organizer/organize.py plan/apply, reads out/plan.tsv + report.md
app/anilist.py    AniList GraphQL (anime): disk cache, request pacing
frontend/src/demoApi.js  static demo build: answers the API from public APIs + a snapshot (docs/demo.md)
systemd/          media-dashboard.service template (installed by setup.sh --service)
frontend/src/     React pages: Discover, Search, Library, Missing, Favorites, Torrents, Downloads, Review, Organizer, details, Settings
setup.sh          one-time install; start.sh serves (rebuilds the frontend when sources change)
tests/            fixture trees in tmp dirs only
```

## Key decisions
- **Plex identity**: the `taggings` table carries `tvdb://`, `imdb://`, `tmdb://` (tag_type 314), so shows map to TVmaze
  exactly through `/lookup/shows`; movies get an exact TMDB id.
- **Have/missing**: Plex episodes whose file still exists + files on disk that Plex doesn't know yet (parsed with
  `O.parse_episode`). Aired-only episodes count as missing (airdate ≤ today). Specials are off by default.
  Year seasons work as-is because TVmaze numbers them by year too (Looney Tunes: 1929, 1930, ...).
- **Pipeline (M3)**: per-item plan in organizer format (`action/src/dst/note`), written to the dashboard's DB and
  to a per-item journal `~/.local/share/media-dashboard/journals/<hash>.jsonl` in the organizer's journal format.
  Not appended to the organizer's `out/journal.jsonl`, because `organize.py undo` reverses that entire file.
  Undo is per item.
  Fresh TVmaze data is fed to `O.tvmaze_match` by priming `O._tvm` (the organizer caches episode lists forever).
- **Never**: open the live Plex DB, use the Plex HTTP API, run sudo, change qBittorrent's interface or seeding
  policy without an explicit click.
