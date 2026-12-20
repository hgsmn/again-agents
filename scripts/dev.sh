#!/usr/bin/env bash
# Runs the orchestrator, the memory service and (if present) the front inside the pod.
# Expects DATABASE_URL to be set (make dev computes it from the CNPG Secret).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export ENV="${ENV:-dev}"
export AUTH_MODE="${AUTH_MODE:-dev}"
export RUNTIME="${RUNTIME:-fake}"
export FAKE_SIMULATE_PR="${FAKE_SIMULATE_PR:-true}"

pids=()
cleanup() { kill "${pids[@]}" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

cd "$ROOT/backend"
# Schema up to date, then demo data (the seed does nothing if equipe-demo already exists).
uv run alembic upgrade head
uv run python scripts/seed_demo.py

uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload &
pids+=($!)
uv run uvicorn app.memory_main:app --host 0.0.0.0 --port 8001 &
pids+=($!)

if [ -f "$ROOT/frontend/package.json" ]; then
  # Front in dev auth mode: sends X-Dev-* headers, matching the backend AUTH_MODE=dev.
  # exec: the recorded pid is npm's own, so cleanup stops it instead of only the subshell.
  (cd "$ROOT/frontend" && VITE_AUTH_MODE=dev exec npm run dev -- --host 0.0.0.0 --port 5173) &
  pids+=($!)
fi

wait -n "${pids[@]}"
