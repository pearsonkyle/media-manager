# Demo site

A static build of the UI that runs entirely in the browser, published to GitHub Pages by
[.github/workflows/pages.yml](../.github/workflows/pages.yml).

| Works in the demo | How |
|---|---|
| Discover (trending, streaming services, TV lists) | Snapshot in `frontend/demo-data/`, refreshed weekly when the repo has a `TMDB_API_KEY` secret |
| Anime tab, airing schedule, anime pages | Live from AniList |
| Show search and show pages | Live from TVmaze |
| Favorites | Saved in the visitor's browser |
| Torrents | Saved results for Blender's open movies, as magnet links |

Library, Missing, Upgrades, Downloads, Review, Organizer and Settings show what they do, with a screenshot.

    cd frontend && npm run build:demo        # → dist-demo/ (set VITE_BASE=/repo-name/ for a sub-path)
    .venv/bin/python scripts/demo_snapshot.py --prune   # re-record from your running dashboard

The snapshot never contains your library: "in library" flags, file paths and download state are stripped.
