# Contributing

Thanks for helping. Keep changes small and focused; one feature or fix per pull request.

## Set up
    ./setup.sh                          # venv, torlink, frontend
    .venv/bin/pip install -r requirements-dev.txt
    ./start.sh --local                  # backend + built UI on http://127.0.0.1:8765
    cd frontend && npm run dev          # live-reloading UI on :5173 (proxies /api to the backend)

Point `[paths]` at a scratch folder while developing. Never test against a real library.

## Before you open a pull request
    .venv/bin/python -m pytest -q       # must pass; tests use temp folders and stubbed services
    cd frontend && npm run build        # must build
    cd frontend && npm run build:demo   # the static demo must build too

CI runs the same checks on every pull request.

## Guidelines
- **Safety first.** Anything that moves or deletes files must stay inside the item's own paths, be journaled and be
  undoable. Add a test with a temp-dir fixture for it.
- **Read Plex's database from a copy only**; don't use the Plex HTTP API.
- **No secrets in code or logs.** Keys and tokens belong in `config.toml`.
- **New settings** go in `config.example.toml` with a one-line comment and a safe default.
- **UI** must work from a 360 px phone to a wide desktop. Check both.
- **Text**: short and plain. Say what happens, not how clever it is.
- New torrent sources belong in [torlink](https://github.com/baairon/torlink) or as a feed indexer in its config.

## Platform support
Linux is the only supported platform. macOS or Windows ports are welcome as long as Linux keeps working.

## Layout
See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
