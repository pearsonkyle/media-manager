#!/bin/sh
# qBittorrent "Run external program on torrent finished" hook, registered by media-dashboard as:
#   <this file> "%I" "%N" "%L" "%F" "%D" "%G"
# Appends one JSON line to ~/.local/share/media-dashboard/finished.jsonl. Fast, and never fails:
# the dashboard may not be running; it catches up from this file when it starts.
home="${HOME:-$(getent passwd "$(id -u)" | cut -d: -f6)}"
dir="$home/.local/share/media-dashboard"
mkdir -p "$dir" 2>/dev/null
py=$(command -v python3 || echo /usr/bin/python3)
"$py" -I -c '
import json, sys, time
keys = ("hash", "name", "category", "content_path", "save_path", "tags")
d = dict(zip(keys, sys.argv[2:8]))
d["ts"] = time.time()
with open(sys.argv[1], "a") as f:
    f.write(json.dumps(d) + "\n")
' "$dir/finished.jsonl" "$@" >/dev/null 2>&1
exit 0
