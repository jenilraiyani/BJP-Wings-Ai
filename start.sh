#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/backend"

if [[ ! -x .venv/bin/python ]]; then
  echo "Run ./setup.sh (or: bash setup.sh) first."
  exit 1
fi

URL="http://127.0.0.1:8000"
echo "QueryCraft AI: ${URL}   API docs: ${URL}/docs"
echo "Press Ctrl+C to stop."

# Open the browser shortly after uvicorn starts (macOS uses 'open'; fallback to xdg-open on Linux).
(
  sleep 3
  if command -v open >/dev/null 2>&1; then
    open "$URL" >/dev/null 2>&1 || true
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL" >/dev/null 2>&1 || true
  fi
) &

exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

