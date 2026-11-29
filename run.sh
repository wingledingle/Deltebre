#!/usr/bin/env bash
# One-command setup: install deps, scrape Denver, build the UI, serve on :8000
set -euo pipefail
cd "$(dirname "$0")"
pip install -q -r requirements.txt
[ -f data/events.db ] && [ "${1:-}" != "--rescrape" ] || (cd scraper && python3 -m denver_events scrape --db ../data/events.db)
(cd web && npm install --silent && npm run build)
exec python3 -m uvicorn server.app:app --host 0.0.0.0 --port "${PORT:-8000}"
