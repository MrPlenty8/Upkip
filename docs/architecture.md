# Architecture

One FastAPI application, one worker process, PostgreSQL, Redis and a Next.js frontend. The browser talks only to the frontend, which forwards `/api/*` to the API, so the session cookie stays first party.

## Rules the code relies on

| Rule | Where it is enforced |
|---|---|
| Every private route names one permission | `staff(...)` and `customer(...)` in `app/context.py`; `tests/test_route_policy.py` checks every route |
| Another customer's record looks nonexistent (404) | `owned()` in `app/context.py` |
| Customers see only listed fields | `app/projections.py` builds each response field by field |
| Customer messages use only declared variables | `app/services/templates.py`, checked in `notify()` |
| Staff cannot name a supplier to a customer | `check_customer_text()` in `app/services/privacy.py` |
| One accepted quote makes one order | Quote row lock plus a unique `orders.quote_version_id` |
| Accepted quotes never change; audit rows are append only | PostgreSQL triggers |
| Stock cannot be oversold | Row locks plus check constraints on `inventory_items` |
| Money is exact | `NUMERIC` in the database, `Decimal` in Python, strings in JSON |

Lock order is always quote, then order, then stock items by id. Keep it when adding code, or two requests can deadlock.

## Requests and transactions

Each request is one transaction, committed before the response is sent. Audit rows, notifications and jobs are written in that same transaction, so they exist only if the change does.

## Background work

`jobs` is a durable queue in PostgreSQL. A failed job retries with growing delays (five attempts by default), then becomes `dead`: it is audited, alerts its owner role, and appears under Failures, where it can be retried or dismissed. A job whose worker died is picked up again after five minutes. Delivery is at least once, so handlers must be safe to repeat.

`app/services/sweeps.py` runs every minute for reminders, expiry, deadlines and overdue work.

`app/services/outreach.py` copies each client request to the separate Outreach dashboard (Upkeep-email-sys) as a signed message. It carries only what the client told us, uses the same queue and retries, and is off until `OUTREACH_INTAKE_URL` and `INTAKE_SECRET` are set. The contract is in [connect-email-system.md](connect-email-system.md). The public website uses the same contract to send enquiries here: `/intake/requests` is forwarded to `routers/connect.py`, which checks the signature and creates the request.

`app/services/automation.py` moves work on through the same queue: it drafts purchase orders when a bought-in quote is accepted, reserves new or freed stock for waiting orders, drafts the invoice on delivery and closes paid orders. Nothing it does sends to a supplier or customer; those stay a person's click.

## Messages

`notify()` always records a portal notice, then queues the first channel the person agreed to. If that channel finally fails, the next one is tried. Consent is checked again at the moment of sending. A STOP reply opts out, and the public form cannot undo it.

An inbound message joins a ticket only if it carries the ticket's secure code, or names the ticket and comes from a known contact of that customer. Everything else waits under Unassigned messages.

## Webhooks

`POST /webhooks/{message|receipt|tracking|payment}` takes JSON with an `external_id`, signed in `X-Upkip-Signature` (hex HMAC-SHA256 of the body with `WEBHOOK_SECRET`). The raw event is stored once per `external_id`, then processed by a job. Real providers sign and format differently, so each needs a small adapter that verifies its own signature and produces this shape.

## Adding a live provider

- Messages: implement `MessageProvider` in `app/providers/messages.py`. Raise `PermanentError` when a retry cannot help and `TransientError` otherwise.
- Payments: implement `PaymentProvider` in `app/providers/payments.py`. Pass the idempotency key on.
- Add the name to `allowed` in `app/config.py`. Unknown names stop the application from starting.

## Choices made while building

| Choice | Reason |
|---|---|
| The operating company is one internal organization; customers are the tenants | Matches the operating model |
| One login belongs to one organization | Mixing staff and customer access on one login is unsafe |
| Only a Customer Admin approves quotes in the portal; anyone holding the secure link can approve too | The workflow requires a secure link; the name, email and address used are recorded |
| Two roles only, admin and client. An admin may approve their own quote; margins below 15% or totals above ZAR 250,000 or USD 15,000 are flagged, not blocked | Chosen by the owner for simplicity |
| Nobody approves a quote they prepared | Separation of duties |
| Exchange rates are typed on each quote line | No rate source has been chosen |
| Deadlines count Monday to Friday, 08:00 to 17:00, Johannesburg time | Starting values, configurable |
| Invoices are pro forma | Tax rules are not confirmed |
| Jobs live in PostgreSQL, not Redis | They commit together with the change that caused them. Redis holds rate limits |
