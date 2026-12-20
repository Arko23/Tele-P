#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# Load local .env if present without overriding an already-exported GEMINI_API_KEY.
if [[ -f "$SCRIPT_DIR/.env" ]]; then
  _caller_api_key="${GEMINI_API_KEY:-}"
  set -a
  # shellcheck disable=SC1091
  source "$SCRIPT_DIR/.env"
  set +a
  if [[ -n "$_caller_api_key" ]]; then
    export GEMINI_API_KEY="$_caller_api_key"
  fi
  unset _caller_api_key
fi

if [[ ! -f "$SCRIPT_DIR/.venv/bin/activate" ]]; then
  echo "Error: Virtual environment not found at $SCRIPT_DIR/.venv" >&2
  exit 1
fi

# shellcheck disable=SC1091
source "$SCRIPT_DIR/.venv/bin/activate"

if [[ "${1:-}" == "--cli" ]]; then
  shift
  exec python "$SCRIPT_DIR/copilot.py" "$@"
fi

if [[ -z "${WAYLAND_DISPLAY:-}" && -z "${DISPLAY:-}" ]]; then
  exec python "$SCRIPT_DIR/copilot.py" "$@"
fi

exec python "$SCRIPT_DIR/gui.py" "$@"
