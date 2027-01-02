#!/usr/bin/env bash
# Build the app and run browser tests against a fresh, seeded database.
# Needs PostgreSQL. Extra arguments go to Playwright.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export APP_ENV=test REDIS_URL=""
export OUTREACH_INTAKE_URL="" INTAKE_SECRET=""  # never send test requests to the live dashboard
export WHATSAPP_PROVIDER=manual  # so the tests cover the list of messages to send by hand
export DATABASE_URL="${E2E_DATABASE_URL:-postgresql+psycopg://fulfillment:change-me-local-only@localhost:5432/fulfillment_e2e}"
export STORAGE_DIR="$ROOT/var/e2e/uploads" PUBLIC_BASE_URL="http://localhost:3100" API_URL="http://localhost:8100"
rm -rf "$ROOT/var/e2e"; mkdir -p "$ROOT/var/e2e"
PIDS=(); trap 'kill "${PIDS[@]}" 2>/dev/null || true' EXIT

cd "$ROOT/backend"
uv run python - <<'PY'
from sqlalchemy import text
from app.db import engine
assert engine.url.database.endswith("_e2e"), "refusing to reset a database that is not named *_e2e"
with engine.begin() as c:
    c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
PY
uv run alembic upgrade head 2>/dev/null
uv run python -m app.cli seed
uv run uvicorn app.main:app --port 8100 > "$ROOT/var/e2e/api.log" 2>&1 & PIDS+=($!)
uv run python -m app.worker > "$ROOT/var/e2e/worker.log" 2>&1 & PIDS+=($!)

cd "$ROOT/frontend"
npm run build > "$ROOT/var/e2e/build.log" 2>&1 || { tail -40 "$ROOT/var/e2e/build.log"; exit 1; }
rm -rf .next/standalone/.next/static && cp -R .next/static .next/standalone/.next/static
rm -rf .next/standalone/public && cp -R public .next/standalone/public
PORT=3100 HOSTNAME=localhost node .next/standalone/server.js > "$ROOT/var/e2e/web.log" 2>&1 & PIDS+=($!)
for _ in $(seq 60); do curl -fs http://localhost:3100/api/ready >/dev/null && break; sleep 0.5; done
curl -fs http://localhost:3100/api/ready >/dev/null || { echo "application did not start"; tail -20 "$ROOT"/var/e2e/*.log; exit 1; }
npx playwright test "$@"
