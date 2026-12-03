#!/usr/bin/env bash
# Launch the Earth Printer FastAPI backend on port 8765.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"

export PYTHONPATH="$HERE:$HERE/.deps:$ROOT/print/.deps:$ROOT/print/research/_env/site${PYTHONPATH:+:$PYTHONPATH}"
PORT="${PORT:-8765}"
HOST="${HOST:-0.0.0.0}"

cd "$HERE"
exec python3 -m uvicorn app:app --host "$HOST" --port "$PORT" "$@"
