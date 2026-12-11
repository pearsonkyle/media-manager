#!/usr/bin/env bash
# Start media-dashboard.
#   ./start.sh            all interfaces (0.0.0.0): this computer + phones on your network (token required off-machine)
#   ./start.sh --lan      this computer + the wifi IP only
#   ./start.sh --local    this computer only
set -euo pipefail
cd "$(dirname "$0")"

# python venv (first run)
if [ ! -x .venv/bin/python ]; then
  py=/opt/miniconda3/bin/python; [ -x "$py" ] || py=python3
  "$py" -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi

# frontend: (re)build when sources are newer than the last build
if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/index.html frontend/vite.config.js -newer frontend/dist/index.html 2>/dev/null | head -1)" ]; then
  export NVM_DIR="$HOME/.nvm"; set +u; . "$NVM_DIR/nvm.sh" >/dev/null; set -u
  ( cd frontend && { [ -d node_modules ] || npm ci --silent; } && npx vite build --logLevel warn )
fi

args=(--all)
case "${1:-}" in
  --local) args=(); shift ;;
  --lan) args=(--lan); shift ;;
esac
exec .venv/bin/python -m app.main "${args[@]}" "$@"
