#!/usr/bin/env bash
# Prove a backup restores: record data, back up, destroy, restore, compare.
# Destroys the local Compose data. Run it in CI or on a disposable machine.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[ "${1:-}" = "--destroy-local-data" ] || { echo "Add --destroy-local-data to continue." >&2; exit 2; }
DC=(docker compose -f "$ROOT/infra/docker-compose.yml")
sql() { "${DC[@]}" exec -T postgres psql -U fulfillment -d fulfillment -Atc "$1"; }
state() { sql "SELECT (SELECT count(*) FROM rfqs), (SELECT string_agg(sha256, ',') FROM documents), (SELECT count(*) FROM audit_log)"; }

printf '%%PDF-1.4 restore test' > /tmp/restore-test.pdf
curl -fsS http://localhost:3000/api/public/rfqs -F 'payload={"company_name":"Restore Test","contact_name":"R","contact_email":"r@example.com","consent_email":true,"destination_country":"Congo","destination_city":"Goma","currency":"USD","items":[{"description":"Pump","quantity":"1"}]}' -F files=@/tmp/restore-test.pdf
BEFORE="$(state)"; BACKUP="$("$ROOT/scripts/backup.sh")"
sql "TRUNCATE rfqs, documents CASCADE" >/dev/null
"${DC[@]}" exec -T api rm -rf /data/uploads
[ "$(state)" != "$BEFORE" ]
"$ROOT/scripts/restore.sh" "$BACKUP" --yes
AFTER="$(state)"
[ "$BEFORE" = "$AFTER" ] || { echo "Mismatch: $BEFORE vs $AFTER" >&2; exit 1; }
FILE="$(sql "SELECT left(storage_key, 2) || '/' || storage_key FROM documents LIMIT 1")"
"${DC[@]}" exec -T api cat "/data/uploads/$FILE" | cmp - /tmp/restore-test.pdf
# The append-only guard must survive a restore.
if sql "DELETE FROM audit_log" 2>/dev/null; then echo "audit guard missing after restore" >&2; exit 1; fi
echo "Restore verified: $AFTER"
