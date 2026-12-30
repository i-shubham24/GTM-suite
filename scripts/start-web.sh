#!/usr/bin/env bash
# Start only the Next.js dashboard. Proxies /api/* to $API_ORIGIN (default http://127.0.0.1:8000).
# Usage: scripts/start-web.sh            (dev server)
#        scripts/start-web.sh prod       (build + production server)
set -euo pipefail
source "$(dirname "$0")/_common.sh"
cd "$ROOT/dashboard/web"
[ -d node_modules ] || npm install
if [ "${1:-dev}" = "prod" ]; then
  npm run build && exec npm run start
else
  exec npm run dev
fi
