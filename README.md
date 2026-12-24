# media-dashboard

**[Try the live demo →](https://pearsonkyle.github.io/media-manager/)** (runs in your browser; browse, search and favorite)

A self-hosted web app for your Plex library. Discover what's trending, see what's missing, find torrents and send them
to qBittorrent, then have downloads filed into Plex's layout automatically. Works on desktop, tablet and phone.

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
## Requirements
- Linux (developed on Pop!_OS 24.04 / Ubuntu 24.04)
- Python 3.11+, Node.js 20+ (24 recommended, via [nvm](https://github.com/nvm-sh/nvm)), git
- [qBittorrent](https://www.qbittorrent.org/) with the Web UI on, "Bypass authentication for clients on localhost" ticked
- Optional: Plex Media Server (for the library index), a free [TMDB](https://www.themoviedb.org/settings/api) API
  key (Discover, movies), `unrar`/`7z` (archived releases), an OpenAI-compatible LLM server (Ask AI)

## Quick start
    git clone <this repo> media-dashboard && cd media-dashboard
    ./setup.sh                 # venv, torlink, frontend, ~/.config/media-dashboard/config.toml
    $EDITOR ~/.config/media-dashboard/config.toml   # media folders, TMDB key
    ./start.sh                 # http://127.0.0.1:8765
    ./setup.sh --service       # optional: start at boot (systemd --user)

On your phone (same wifi): open **Settings** and scan the QR code. Set `trust_lan = true` to skip the token on your
home network. Over Tailscale, `tailscale serve --bg --set-path /media http://127.0.0.1:8765` puts it at
`https://<machine>.<tailnet>.ts.net/media/`; list your account in `tailscale_users` to skip the token. Can't connect? See [docs/troubleshooting.md](docs/troubleshooting.md).

## Posters and upgrades
- Posters for your own library come from the copies Plex keeps, stored as thumbnails in the dashboard's cache, so
  they still show when TMDB or TVmaze are unreachable. Titles you don't own still load from those sites.
- Click a missing episode to search for just that one.
- Upgrading: tick the box to delete your lower-resolution copy. It is deleted only after the new file is filed and
  measures higher (same running time, not a special edition or a multi-episode file); otherwise it waits in Review.

## Configuration
Everything lives in `~/.config/media-dashboard/config.toml`; [config.example.toml](config.example.toml) documents
each setting. The ones you'll likely change:

| Section | What |
|---|---|
| `[paths]` | Your media root, Movies and TV folders, and qBittorrent's Incoming / incomplete folders (same drive) |
| `[tmdb]` | `api_key` (or the `TMDB_API_KEY` environment variable) |
| `[server]` | `port`, `auth_token` for other devices, `trust_lan` |
| `[plex]` | `db_dir`, if Plex isn't installed from the .deb |
| `[llm]` | OpenAI-compatible endpoints for Ask AI |
| `[pipeline]` | Auto-filing on/off |

Data (SQLite, caches, undo journals) is kept in `~/.local/share/media-dashboard/`.

## Safety
- Only video and subtitle files are downloaded. Torrents added here wait until their file list is known; programs,
  scripts, archives (RAR/ZIP), images and text are switched off before the download starts. A torrent with no video
  in it stays paused and says why. Before filing, each file's contents are checked too, so a program renamed to
  `.mkv` or `.srt` is never filed. **Check a file** runs the same checks on any file, in your browser. They're also
  published on their own, with a file-type model, as [magika-safety](https://huggingface.co/pearsonkyle/magika-safety).
- Before a download is filed by itself, a few frames of each video are played in a sandbox (no network, no other files).
  Damaged, cut-short or copy-protected videos go to Review. This needs bubblewrap: `sudo apt install bubblewrap`.
- Nothing is copied across drives: files are renamed in place. Every action is journaled and can be undone.
- Downloads are filed automatically only when the title is confirmed by TMDB or TVmaze and nothing collides.
  Everything else goes to **Review**. Details: [docs/auto-filing.md](docs/auto-filing.md).
- The organizer only plans until you press Apply, and it lists every deletion first.
- Plex's database is read from a copy, never opened live. qBittorrent settings change only when you click.

## Contributing
Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Linux only for now; macOS and
Windows support is open for anyone who wants it.

## License
[MIT](LICENSE)
