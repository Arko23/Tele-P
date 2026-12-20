#!/usr/bin/env bash
set -euo pipefail

# Toggle Pause / Continue in the running Tele-P (টেলি-P) GUI.
# Bind this script to your physical Pause key (or any key) in:
#   KDE System Settings -> Keyboard -> Shortcuts -> Add New -> Command or Script

if [[ -n "${XDG_RUNTIME_DIR:-}" && -f "$XDG_RUNTIME_DIR/tele-p.pid" ]]; then
  PID_FILE="$XDG_RUNTIME_DIR/tele-p.pid"
else
  PID_FILE="/tmp/tele-p-$(id -u).pid"
fi

if [[ ! -f "$PID_FILE" ]]; then
  echo "Tele-P GUI is not running." >&2
  exit 1
fi

PID="$(cat "$PID_FILE")"
if kill -0 "$PID" 2>/dev/null; then
  kill -USR1 "$PID"
else
  rm -f "$PID_FILE"
  echo "Tele-P GUI is not running (stale PID file cleaned)." >&2
  exit 1
fi
