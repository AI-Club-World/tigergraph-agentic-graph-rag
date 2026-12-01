#!/usr/bin/env bash
# Starts the app for the live demo: the API (http://127.0.0.1:8000) and the web UI
# (http://localhost:5173, Round-2 page at /round2). The graph must already be loaded (build.sh);
# no questions file is needed. run.sh is different: it answers a questions file in batch.
set -euo pipefail
cd "$(dirname "$0")"
python3 -m uvicorn ogr.api.main:app --app-dir backend/src --host 127.0.0.1 --port 8000 &
API_PID=$!
trap 'kill $API_PID 2>/dev/null || true' EXIT
cd frontend
[ -d node_modules ] || npm ci
npm run dev
