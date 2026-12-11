# media-dashboard

A local web app for the Plex library: what's trending and streaming, search, what's missing, torrent search
(torlink) → qBittorrent, automatic filing into Plex naming, a review queue, and the library-wide organizer.
Works on desktop and on your phone (same wifi).

## Screenshots

<p align="center"><img src="docs/media/demo-mobile.gif" width="300" alt="Phone demo"></p>

<table>
<tr>
<td width="50%" valign="top"><img src="docs/media/desktop-discover.jpg" width="440"><br><b>Discover</b>: Trending, streaming services (Netflix, Disney+, HBO…), airing today, top rated and new shows. What you own is badged; favorite anything.</td>
<td width="50%" valign="top"><img src="docs/media/desktop-anime.jpg" width="440"><br><b>Anime</b>: AniList trending, this and next season, top rated and popular, with genre and series/film filters and next-episode countdowns. TMDB is one tap away.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/tablet-anime-schedule.jpg" width="440"><br><b>Airing schedule</b>: The next 7 days of anime episodes grouped by day, in your local time.</td>
<td width="50%" valign="top"><img src="docs/media/tablet-anime-detail.jpg" width="440"><br><b>Anime page</b>: Where it streams, synopsis, related titles, torrents by romaji or English title, and a jump to your episodes and what's missing.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/desktop-missing.jpg" width="440"><br><b>What's missing</b>: Aired episodes you don't have, per show and season, each one tap from a torrent search.</td>
<td width="50%" valign="top"><img src="docs/media/desktop-upgrades-shows.jpg" width="440"><br><b>Upgrades</b>: Every movie and episode below 720p, 1080p or 4K, measured from the files themselves, with a resolution bar per season.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/media/desktop-torrents.jpg" width="440"><br><b>Torrents</b>: torlink search ranked by fit and quality, sent to qBittorrent over the VPN. Only video and subtitles are downloaded, then filed into Plex's layout.</td>
<td width="50%" valign="top"><img src="docs/media/desktop-organizer.jpg" width="440"><br><b>Organizer</b>: Runs the media-organizer plan, then lets you review what it couldn't decide: delete the extras, hide what you keep.</td>
</tr>
</table>

Every page is in [`docs/media/`](docs/media) for phone (`mobile-*`), tablet (`tablet-*`) and desktop (`desktop-*`),
plus the full demo reel `demo-mobile.mp4`.

## Start
    ./start.sh            # all interfaces (0.0.0.0): this computer + phones on your network
    ./start.sh --lan      # only this computer + the current wifi IP
    ./start.sh --local    # this computer only
    ./run.sh              # same as start.sh

Open http://127.0.0.1:8765. For your phone, open **Settings** on the computer and scan the QR code (same wifi).
With `trust_lan = true` in `[server]` (set in your config), phones and tablets on your home wifi get in without a
token. Everything else (docker, Tailscale, the VPN) still needs the token from config.toml (the QR link sets a cookie,
so you scan once). Anyone on your wifi can then use the dashboard, including deleting files. Listening on 0.0.0.0 also exposes the port on other interfaces (tailscale0, docker0, nordlynx); the token
protects those too. A DHCP change doesn't need a restart.

**NordVPN blocks LAN access** while connected with its firewall on. Settings shows a red warning when that's the
case. Fix it once with `nordvpn set lan-discovery on`. If ufw is active, allow the port from your LAN:
`sudo ufw allow from 192.168.1.0/24 to any port 8765 proto tcp`.

**One phone can't connect but other devices can?** Settings → "Devices seen" lists every device that reached the
server. If the phone isn't there, the block is on the phone or the router:
- Type `http://` explicitly. Browsers with "HTTPS-only" / "Always use secure connections" turn it into https, which fails.
- A VPN on the phone (the NordVPN app, iCloud Private Relay, a work profile VPN) sends 192.168.x.x into the tunnel. In the
  NordVPN app, turn on "LAN discovery" (or "Allow local network access") if it offers one, or disconnect it to test.
- iPhone with Chrome/Firefox/Brave: Settings → Apps → *browser* → **Local Network** on (Safari doesn't need it).
  iOS also offers "Limit IP Address Tracking" per wifi network; turn it off for your home network.
- The phone must be on the same wifi, not a guest network (guest networks isolate clients) and not on mobile data
  (iOS "Wi-Fi Assist", Android "switch to mobile data"). Its wifi address should start with 192.168.1.
- Some routers have "AP/client isolation" on one band only (2.4 vs 5 GHz): try the other band.

`start.sh` creates the Python venv on first run and rebuilds the React frontend when its sources changed (Node via nvm).

### Run it at boot (systemd --user)
Settings → Services shows whether the unit is enabled, active and lingering. To install:

    mkdir -p ~/.config/systemd/user
    cp ~/Programs/misc/media-dashboard/systemd/media-dashboard.service ~/.config/systemd/user/
    systemctl --user daemon-reload
    systemctl --user enable --now media-dashboard
    journalctl --user -u media-dashboard -f          # logs
    loginctl enable-linger "$USER"                   # start at boot, without logging in (like Plex)

A user unit can't wait on Plex or the drive mount (both are system units), so the dashboard itself waits up to 10
minutes for `/mnt/media` and won't file or organize anything while the drive is missing (the Drive dot turns red).

Stop/remove: `systemctl --user disable --now media-dashboard`.

## Files
- Config: `~/.config/media-dashboard/config.toml` (mode 600): TMDB credentials, phone token, `[bestfit]` torrent
  weights, `[pipeline]` (`auto_apply`, `stable_seconds`), `[torlink] node`.
- State: `~/.local/share/media-dashboard/`: `dashboard.db` (SQLite), `finished.jsonl` (qBittorrent hook),
  `journals/<hash>.jsonl` (per-download journal, organizer format), `organizer-backups/`, `cache/`.

## Pages
- **Discover**: TMDB trending, per streaming service (Netflix, Max, Disney+, Hulu, Prime, Apple TV+, Paramount+,
  Peacock, AMC+, Crunchyroll, Starz), TVmaze airing today / popular / top / new. "In library" badges.
- **Discover → Anime**: AniList (default) with trending, this/next season, a 7-day airing schedule by day, top
  rated, all-time popular, genre and series/film filters, and search. Each title opens an anime page with where it
  streams (Crunchyroll, Netflix…), next-episode countdown, related titles, torrent search by romaji or English title,
  and a link to the matching TVmaze/TMDB page (episodes, missing). A TMDB view is one tap away. AniList allows ~30
  requests/min: responses are cached on disk and requests are paced.
- **Search**: shows + movies, or "Ask AI" (the LLM plans queries and ranks real TVmaze results only).
- **Library / Missing / show pages**: Plex DB (read from a copy) + a disk scan; completeness per season against
  TVmaze, with search links for missing episodes and seasons.
- **Torrents**: torlink's sources: YTS, The Pirate Bay, EZTV, Nyaa, SubsPlease and Knaben (a meta-search over many
  public trackers), plus AnimeTosho as an indexer in `~/.config/torlink/config.json`. The same torrent from several
  sources is shown once (torlink merges by info hash, keeping the best seeder count); the same release re-uploaded under
  another hash (same name, size within 2%) is folded into its best-seeded copy ("2 copies"). A source that's down shows
  as a quiet "offline" note. Knaben lives on torlink's local branch `local/sources` (it replaced BitTorrented, which
  now refuses requests): rebuild with `npm ci && npm run build` there. Best-fit or seeder sort, CAM/TS flagged, results checked against your library
  ("You have 720p", "upgrade"). Get → qBittorrent (`category`, `autoTMM`, tag `dash`) and the request is remembered.
- **Downloads**: live list with pause/resume/recheck/category/remove; History (with Undo); Settings: speed limits,
  alternative speeds, VPN interface binding (only changed after you confirm), seeding policy (read-only), and the
  auto-filing hook.
- **Review**: downloads that weren't filed automatically. Edit the identity (TMDB/TVmaze lookup), preview the plan,
  compare quality with copies you already have (mediainfo), choose per copy: use new and delete old / keep old and
  delete new / keep both (movie editions `{edition-…}`, TV versions ` - label`). Deleting any video asks again.
  Skip leaves the files.
- **Upgrades**: everything below 1080p (or 720p / 4K). Movies with resolution, codec, bitrate and size; shows as
  per-season resolution bars. Search links carry the upgrade context. Hide items you're happy with. Files Plex
  hasn't analysed are read with mediainfo in the background, falling back to the resolution in the filename.
- **Organizer → Needs a decision**: what the plan left alone, grouped (orphaned subtitles, audio tracks, unnumbered
  episodes, extras, yearless movies, possible duplicates). Select and delete what you don't need (refuses active
  downloads and files the plan still moves; logged to `organizer-decisions.jsonl`), or hide what you keep.
- **Organizer**: runs `organize.py plan` (backs up the previous plan.tsv/report.md first), shows the report, every
  deletion and the moves, the Plex freshness check, and applies only after a dialog that lists all deletions.

## Auto-filing

Junk is never downloaded: once a torrent's file list arrives, everything but video and subtitle files (samples,
.nfo/.txt, images, ad clips) is set to "don't download". Releases without a playable video (RARs) are left alone.
`[pipeline] skip_junk_files = false` turns this off.
Finished downloads are filed into `Movies/Title (Year)/Title (Year).ext` or
`TV Shows/Show (Year)/Season NN/Show (Year) - SNNENN - Title.ext` (specials in `Season 00`, year seasons as
`Season 1930`), subtitles carried along (`Subs/2_English.srt` → `.en.srt`), extras in Plex's folder names, junk deleted
(samples, NFO, images, ad clips; nothing else). RAR/7z/zip sets are extracted with unrar/7z, verified, then deleted.
- Completion: the dashboard watches qBittorrent, and qBittorrent runs `hooks/qb-finished.sh` (appends to
  finished.jsonl even when the dashboard is down; read on start). It waits until qBittorrent has let go and the files
  are unchanged for 10 s.
- Identity: your request wins; otherwise the file name confirmed by TMDB (movies) or TVmaze (shows). The LLM only
  proposes and must be confirmed the same way.
- Filed automatically only when the identity is confirmed, nothing collides (case-insensitively), every delete is junk
  inside the download, and the library doesn't already have it. Everything else goes to Review. Incoming
  (uncategorized) always goes to Review.
- Only the download's own files are touched, renames only (same filesystem). Every action is logged; Undo moves files
  back (deleted junk can't be restored).

## Tests
    .venv/bin/python -m pytest -q     # fixture trees in temp dirs only; qBittorrent/TMDB/TVmaze stubbed
    # tests/test_organizer.py covers the fixes to ~/Programs/misc/media-organizer/organize.py

## Develop
    cd frontend && npm run dev     # Vite on :5173, proxies /api to the running backend
