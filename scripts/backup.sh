#!/usr/bin/env bash
# Back up the Docker Compose database and uploaded files.
# Usage: scripts/backup.sh [folder]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$ROOT/var/backups/$(date -u +%Y%m%dT%H%M%SZ)}"
DC=(docker compose -f "$ROOT/infra/docker-compose.yml")
umask 077; mkdir -p "$OUT"
# Database first: files are written before their rows, so every row in the dump has its file.
"${DC[@]}" exec -T postgres pg_dump -U fulfillment -Fc fulfillment > "$OUT/database.dump"
"${DC[@]}" exec -T api tar -C /data -cf - . > "$OUT/files.tar"
(cd "$OUT" && shasum -a 256 database.dump files.tar > SHA256SUMS)
echo "$OUT"
