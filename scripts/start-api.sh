#!/usr/bin/env bash
# Start only the FastAPI backend. Usage: scripts/start-api.sh [--reload] [--port 8000] [--host 127.0.0.1]
set -euo pipefail
source "$(dirname "$0")/_common.sh"
ensure_env; ensure_venv
cd "$ROOT"
exec "$PY" cli.py serve "$@"
