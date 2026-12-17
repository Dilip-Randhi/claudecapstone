#!/usr/bin/env bash
# Usage: run_py.sh <script.py> [closed|open]
#   closed (default for guards): no interpreter => block the tool call (exit 2). Security fails closed.
#   open: no interpreter => warn and allow (formatting / test hooks).
HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=_py.sh
. "$HERE/_py.sh"
script="$1"; mode="${2:-closed}"
if ! find_python; then
  echo "hook ${script}: no Python interpreter found (run 'make setup')." >&2
  [ "$mode" = "closed" ] && exit 2
  exit 0
fi
exec "$PY" "$HERE/$script"
