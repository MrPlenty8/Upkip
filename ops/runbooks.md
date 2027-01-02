# Runbooks

Commands assume the repository root. `DC` stands for `docker compose -f infra/docker-compose.yml`.

## Before the first production deployment

Nothing has been deployed. `infra/docker-compose.yml` is for local use: do not expose it to the internet. For the VPS use [infra/vps](../infra/vps/README.md), which covers steps 2 to 4, 6 and the nightly backup.

1. Resolve the open decisions in [implementation-status.md](../docs/implementation-status.md).
2. Put a TLS proxy in front of the frontend. It **must** overwrite `X-Forwarded-For` with the real client address; otherwise visitors can fake their address and avoid rate limits. Limit request bodies to about 55 MB.
3. Do not publish the API, PostgreSQL or Redis ports. Webhooks can arrive through `/api/webhooks/...`.
4. Set `APP_ENV=production`, `COOKIE_SECURE=true`, `PUBLIC_BASE_URL`, `REDIS_URL`, and random `SECRET_KEY` and `WEBHOOK_SECRET` values. The application refuses to start with placeholders or fake providers. Use `disabled` for providers you do not have.
5. Give the application its own database user without `TRUNCATE` or ownership of `audit_log`. The append-only trigger does not stop a table owner.
6. Create the first administrator: `python -m app.cli create-admin --email you@company --name "Your Name"`.
7. Schedule backups, copy them off the machine, encrypt them, and run a restore test.

## Deploy a new version

1. Take a backup.
2. Run `alembic upgrade head` once, then restart the API, worker and frontend.
3. Check `/api/ready` and the Failures page.

## Back up and restore

```bash
scripts/backup.sh [folder]              # database, uploaded files, checksums
scripts/restore.sh <folder> --yes       # replaces ALL current data
scripts/test-restore.sh --destroy-local-data   # full drill; disposable machines only
```

CI runs the drill on every push. These scripts work on the Compose stack; a hosted database needs its provider's equivalent. Backups contain customer data, so protect them.

## A failed automation

1. Open **Failures**. Each entry shows the error, the owner and the stored payload.
2. Fix the cause, then choose **Try again**. Repeating is safe: messages, events and payments are deduplicated.
3. If it was handled another way, choose **Dismiss** and say how.
4. A failed message has already been tried on the person's other allowed channels. For a quote, staff can copy the secure link from the quote page.

## Records that disagree

**Failures** also lists differences:

| Section | Meaning | Action |
|---|---|---|
| Stock | Reserved stock does not match orders | Should never happen. Stop picking that item and investigate its movements |
| Integration events | An event failed or is stuck | Check the worker is running, then retry |
| Messages without receipt | Accepted a day ago, no delivery receipt | Check the provider |
| Payments | Amount, currency or invoice state did not match | Finance compares it with the provider. The invoice was not marked paid |

## The worker stopped

Symptoms: no messages, reminders or payment links. Restart it with `$DC restart worker`. Queued work is kept, and several workers can run at once.

## Someone loses access or leaves

An administrator removes access under **Staff** or the customer's page. All their sessions end at once. After changing `SECRET_KEY`, all quote links, invitations and reply codes stop working; sessions continue.

## Suspected data exposure

1. Remove the person's access, or deactivate the customer, to end their sessions.
2. Filter the **Audit log** by record or action to see what changed. Reading a record is not audited, except for viewing quote links.
3. Keep the API logs. They hold request ids and route names, never link tokens.
