#!/bin/bash
set -u

web_port="${PORT:-3000}"

cd /app/api
uvicorn app.main:app --host 127.0.0.1 --port 8000 &
api_pid=$!

(cd /app/web && npm run start -- --hostname 0.0.0.0 --port "$web_port") &
web_pid=$!

cleanup() {
  trap - EXIT
  kill "$api_pid" "$web_pid" 2>/dev/null || true
  wait "$api_pid" "$web_pid" 2>/dev/null || true
}
trap cleanup EXIT

wait -n "$api_pid" "$web_pid"
