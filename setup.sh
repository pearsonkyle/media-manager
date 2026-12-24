#!/usr/bin/env bash
# One-time setup on Linux. Safe to re-run: it only adds what's missing.
#   ./setup.sh            Python venv, torlink, frontend build, config file
#   ./setup.sh --service  also install + start the systemd --user service (starts at boot)
set -euo pipefail
cd "$(dirname "$0")"
REPO=$(pwd)
TORLINK_REPO=https://github.com/baairon/torlink.git
TORLINK_REF=c7e4e20            # tested upstream commit; patches/ adds the Knaben source on top
CONF_DIR=${MEDIA_DASHBOARD_CONFIG_DIR:-$HOME/.config/media-dashboard}

say() { printf '\033[1;33m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31mxx\033[0m %s\n' "$*" >&2; exit 1; }

# --- prerequisites
command -v git >/dev/null || die "git is required"
PY=${PYTHON:-python3}
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null || die "Python 3.11+ is required (set PYTHON=/path/to/python3.12)"
export NVM_DIR="$HOME/.nvm"; [ -s "$NVM_DIR/nvm.sh" ] && { set +u; . "$NVM_DIR/nvm.sh" >/dev/null; nvm use --silent "$(cat .nvmrc)" >/dev/null 2>&1 || true; set -u; }
command -v node >/dev/null || die "Node.js $(cat .nvmrc)+ is required (https://github.com/nvm-sh/nvm, then: nvm install $(cat .nvmrc))"
[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 20 ] || die "Node.js 20+ is required (found $(node --version))"

# --- python
say "Python venv"
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

command -v bwrap >/dev/null || say "Optional: 'sudo apt install bubblewrap' lets the app test that downloads really play"

# --- torlink (torrent search). Skipped if config.toml points [torlink] dir somewhere else.
if ! grep -qE '^\s*dir\s*=\s*"[^"]+"' "$CONF_DIR/config.toml" 2>/dev/null; then
  if [ ! -f vendor/torlink/dist/cli.cjs ]; then
    say "torlink → vendor/torlink"
    [ -d vendor/torlink/.git ] || git clone -q "$TORLINK_REPO" vendor/torlink
    git -C vendor/torlink checkout -q "$TORLINK_REF"
    git -C vendor/torlink apply --check "$REPO/patches/torlink-knaben.patch" 2>/dev/null && git -C vendor/torlink apply "$REPO/patches/torlink-knaben.patch"
    (cd vendor/torlink && npm ci --silent && npm run build --silent)
  fi
fi

# --- frontend
say "Frontend build"
(cd frontend && npm ci --silent && npx vite build --logLevel warn)

# --- config
if [ ! -f "$CONF_DIR/config.toml" ]; then
  say "Config → $CONF_DIR/config.toml"
  mkdir -p "$CONF_DIR"
  tok=$("$PY" -c 'import secrets; print(secrets.token_urlsafe(24))')
  sed "s|^auth_token = \"\"|auth_token = \"$tok\"|" config.example.toml > "$CONF_DIR/config.toml"
  chmod 600 "$CONF_DIR/config.toml"
  NEW_CONFIG=1
fi

# --- optional: systemd --user service
if [ "${1:-}" = "--service" ]; then
  say "systemd --user service"
  mkdir -p "$HOME/.config/systemd/user"
  sed "s|@REPO@|$REPO|g" systemd/media-dashboard.service > "$HOME/.config/systemd/user/media-dashboard.service"
  systemctl --user daemon-reload
  systemctl --user enable --now media-dashboard
  echo "   Keep it running while logged out: loginctl enable-linger \"\$USER\""
fi

cat <<MSG

Done. Next:
  1. Edit $CONF_DIR/config.toml: [paths] (your media folders), [tmdb] api_key, [plex] db_dir if Plex isn't a .deb install.
  2. Start: ./start.sh      → http://127.0.0.1:8765  (Settings shows the phone link)
  3. Start at boot: ./setup.sh --service
MSG
[ -n "${NEW_CONFIG:-}" ] && echo "  (A random auth_token was written to the config for off-machine access.)"
exit 0
