#!/usr/bin/env bash
# Replace the Docker Compose database and files with a backup.
# Usage: scripts/restore.sh <backup folder> --yes
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IN="${1:?backup folder required}"
[ "${2:-}" = "--yes" ] || { echo "This replaces all current data. Add --yes to continue." >&2; exit 2; }
DC=(docker compose -f "$ROOT/infra/docker-compose.yml")
(cd "$IN" && shasum -a 256 -c SHA256SUMS)
"${DC[@]}" stop web api worker
"${DC[@]}" exec -T postgres dropdb -U fulfillment --if-exists --force fulfillment
"${DC[@]}" exec -T postgres createdb -U fulfillment fulfillment
"${DC[@]}" exec -T postgres pg_restore -U fulfillment -d fulfillment --exit-on-error < "$IN/database.dump"
"${DC[@]}" run --rm -T --no-deps api sh -c 'rm -rf /data/uploads /data/fake-outbox && tar -C /data -xf -' < "$IN/files.tar"
# Applies any migrations newer than the backup.
"${DC[@]}" up -d --wait
