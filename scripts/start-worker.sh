#!/usr/bin/env bash
# Start only the 24/7 polling worker. Usage: scripts/start-worker.sh [--interval 15] [--once]
set -euo pipefail
source "$(dirname "$0")/_common.sh"
ensure_env; ensure_venv
cd "$ROOT"
exec "$PY" cli.py worker "$@"
