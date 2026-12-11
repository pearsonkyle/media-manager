#!/usr/bin/env bash
# Same as start.sh (the spec calls it run.sh).
exec "$(dirname "$0")/start.sh" "$@"
