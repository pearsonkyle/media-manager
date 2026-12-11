# media-dashboard — plan

One Python process (FastAPI + uvicorn) serving a React + Vite + Tailwind SPA (`frontend/`, built to `frontend/dist`).
Listens on 127.0.0.1 and (with `./start.sh`) the wifi IP for phone access; never 0.0.0.0. Off-machine requests
need the token from config.toml (phone gets it once via QR/link → cookie). No Tailscale (user runs NordVPN).
State: `~/.local/share/media-dashboard/dashboard.db` (SQLite). Config: `~/.config/media-dashboard/config.toml`.
The organizer is imported, not forked: `sys.path += [~/Programs/misc/media-organizer]; import organize as O, llm`.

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
app/nlsearch.py   LLM → TVmaze queries/filters → LLM ranks *only real ids* (thread + timeout)
app/torrents.py   torlink `search` subprocess, quality parse (O.G, O.LOW_SOURCE), best-fit score, library check
app/qbit.py       qBittorrent Web API client (localhost, no login) + completion watcher (items table)
app/filing.py     per-item plan/apply/undo (pure: roots + lookups passed in; organizer helpers + row/journal formats)
app/pipeline.py   hook install, finished.jsonl ingest, stable wait, identify (intent > name+TMDB/TVmaze > LLM proposal), worker
hooks/qb-finished.sh   appends one JSON line to finished.jsonl; never fails
app/organizer.py  runs organize.py plan/apply (its own venv), reads out/plan.tsv + report.md
systemd/          media-dashboard.service (systemd --user; not enabled)
frontend/src/     React pages: Discover, Search, Library, Missing, Favorites, Torrents, Downloads, Review, Organizer, details, Settings
start.sh/run.sh   venv + frontend build if needed, then serve (localhost + wifi)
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
  I'm not appending to `media-organizer/out/journal.jsonl`, because `organize.py undo` reverses that entire file.
  Undo is per item.
  Fresh TVmaze data is fed to `O.tvmaze_match` by priming `O._tvm` (the organizer caches episode lists forever).
- **Never**: open the live Plex DB, use the Plex HTTP API, run sudo, bind 0.0.0.0, change qBittorrent's
  interface or seeding policy without an explicit click.

## Milestones
1. Read-only: discover, search, library, missing (verify Breaking Bad + King of the Hill vs disk).
2. Torrent search + qBittorrent panel; Big Buck Bunny add → .incomplete → Movies → gone from qB; clean up.
3. Pipeline on fixtures, then real Big Buck Bunny → `Movies/Big Buck Bunny (2008)/…mp4 + .en.srt`, undo, delete.
4. Review queue, upgrades, organizer panel, systemd unit, README.
