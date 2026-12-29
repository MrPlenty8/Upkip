# Upkeep

A private B2B sourcing and fulfillment system. A business asks for a quote, approves it, and follows the order to delivery. Staff source, price, pack, dispatch and support it.

- The public site only collects requests for quotes. There is no public checkout.
- Supplier names, costs, margins and internal notes stay private.
- Every email, SMS, WhatsApp and payment provider is a local fake by default. Nothing is sent and no money moves.

See [docs/implementation-status.md](docs/implementation-status.md) for what works, test results and what production still needs.

## Run it with Docker

```bash
docker compose -f infra/docker-compose.yml up -d --build --wait
docker compose -f infra/docker-compose.yml exec api python -m app.cli seed
```

Open <http://localhost:3000>. API documentation is at <http://localhost:8000/docs>.

## Run it without Docker

You need [uv](https://docs.astral.sh/uv/) and Node.js 22 or newer.

```bash
scripts/local-postgres.sh start            # PostgreSQL 16 in .local/, port 5432

cd backend
uv sync --python 3.12
uv run alembic upgrade head
uv run python -m app.cli seed
uv run uvicorn app.main:app --reload       # terminal 1, port 8000
uv run python -m app.worker                # terminal 2: messages, reminders, payment links

cd frontend
npm ci
npm run dev                                # terminal 3, port 3000
```

Redis is optional locally. To change settings, copy [infra/.env.example](infra/.env.example) to `.env` in the repository root.

## Demo accounts

`seed` creates these accounts with the password `upkeep-local-demo`. It refuses to run in production.

| Account | Role |
|---|---|
| `buyer@demo-mining.example` | Customer administrator: approves quotes, sees invoices |
| `site@demo-mining.example` | Customer user |
| `sales@`, `sourcing@`, `warehouse@`, `support@`, `ops-manager@`, `finance@`, `sysadmin@upkeep.example` | Staff |

Fake messages are saved as JSON files in `backend/var/fake-outbox/` (`/data/fake-outbox` in Docker).

## Test it

```bash
cd backend && uv run ruff check . && uv run pytest      # needs PostgreSQL
cd frontend && npm run lint && npm run typecheck && npm test
npx playwright install chromium                          # once, in frontend/
scripts/e2e.sh                                           # browser tests; PW_CHANNEL=chrome uses installed Chrome
```

GitHub Actions runs all of these, builds the containers, and proves a backup can be restored.

## Layout

```text
backend/   FastAPI API, background worker, migrations, tests
frontend/  Next.js public site, customer portal and staff console
docs/      operating rules, architecture, status
infra/     Docker Compose and environment example
ops/       runbooks, acceptance checklist, definition of done
scripts/   local database, browser tests, backup and restore
```
