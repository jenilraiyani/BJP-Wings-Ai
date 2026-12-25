#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

NO_ML=0
if [[ "${1:-}" == "--no-ml" ]]; then
  NO_ML=1
fi

# Find Python 3.12+
PYTHON_BIN=""
for candidate in python3.15 python3.14 python3.13 python3.12 python3; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)"; then
      PYTHON_BIN="$candidate"
      break
    fi
  fi
done

if [[ -z "$PYTHON_BIN" ]]; then
  echo "Python 3.12 or newer was not found."
  echo "Install it from https://www.python.org/downloads/macos/ or with: brew install python@3.12"
  exit 1
fi

if ! command -v npm >/dev/null 2>&1; then
  echo "Node.js 22 or newer was not found."
  echo "Install it from https://nodejs.org or with: brew install node"
  exit 1
fi

NODE_MAJOR="$(node -p "process.versions.node.split('.')[0]")"
if (( NODE_MAJOR < 22 )); then
  echo "Node.js 22 or newer is required (found v$(node -v | tr -d 'v'))."
  exit 1
fi

echo "Using Python: $($PYTHON_BIN --version) ($PYTHON_BIN)"
echo "Using Node:   $(node --version)"

# Helpful note for SQL Server (pyodbc) on macOS
if ! command -v odbcinst >/dev/null 2>&1; then
  echo "Note: unixodbc was not found. If pyodbc install fails or you need SQL Server, run: brew install unixodbc"
fi

if [[ ! -x backend/.venv/bin/python ]]; then
  echo "Creating Python virtual environment at backend/.venv ..."
  "$PYTHON_BIN" -m venv backend/.venv
fi

VENV_PY="backend/.venv/bin/python"
"$VENV_PY" -m pip install --upgrade pip
"$VENV_PY" -m pip install -r backend/requirements.txt

if (( NO_ML == 1 )); then
  echo "Skipping PyTorch. Local Hugging Face models and training will be unavailable."
else
  # On macOS (especially Apple Silicon), install standard PyPI wheels instead of the CPU-only index.
  "$VENV_PY" -m pip install "torch>=2.16" "transformers>=5.27,<6" "sentencepiece>=0.2.1"
fi

"$VENV_PY" backend/scripts/init_env.py

if [[ ! -f samples/voters_sample.db ]]; then
  "$VENV_PY" backend/scripts/create_sample_db.py
fi

pushd frontend >/dev/null
npm ci
npm run build
popd >/dev/null

chmod +x setup.sh start.sh

echo
echo "Setup finished. Run ./start.sh (or: bash start.sh) to open QueryCraft AI."
