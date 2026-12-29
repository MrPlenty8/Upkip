#!/usr/bin/env bash
# Run PostgreSQL 16 locally without Docker, using npm-distributed binaries.
# Usage: scripts/local-postgres.sh start|stop|status
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOCAL="$ROOT/.local"; DATA="$LOCAL/pgdata"; PORT="${PGPORT:-5432}"
VERSION="16.16.0-beta.19"
case "$(uname -s)-$(uname -m)" in
  Darwin-arm64) PLATFORM=darwin-arm64 ;;
  Darwin-x86_64) PLATFORM=darwin-x64 ;;
  Linux-x86_64) PLATFORM=linux-x64 ;;
  *) echo "Unsupported platform; use Docker Compose instead." >&2; exit 1 ;;
esac
BIN="$LOCAL/node_modules/@embedded-postgres/$PLATFORM/native/bin"

install_binaries() {
  [ -x "$BIN/postgres" ] && return
  mkdir -p "$LOCAL"
  [ -f "$LOCAL/package.json" ] || echo '{"private":true}' > "$LOCAL/package.json"
  (cd "$LOCAL" && npm install --no-audit --no-fund "@embedded-postgres/$PLATFORM@$VERSION")
}

case "${1:-}" in
  start)
    install_binaries
    if [ ! -f "$DATA/PG_VERSION" ]; then
      PW="$(mktemp)"; trap 'rm -f "$PW"' EXIT
      echo "change-me-local-only" > "$PW"
      "$BIN/initdb" -D "$DATA" -U fulfillment --pwfile="$PW" --auth=scram-sha-256 -E UTF8 --locale=C >/dev/null
    fi
    "$BIN/pg_ctl" -D "$DATA" status >/dev/null 2>&1 || \
      "$BIN/pg_ctl" -D "$DATA" -l "$LOCAL/postgres.log" -o "-p $PORT -c listen_addresses=127.0.0.1 -c unix_socket_directories=''" -w start
    cd "$ROOT/backend" && PGPORT="$PORT" uv run --quiet python -m app.cli create-databases
    ;;
  stop) "$BIN/pg_ctl" -D "$DATA" -m fast stop ;;
  status) "$BIN/pg_ctl" -D "$DATA" status ;;
  *) echo "Usage: $0 start|stop|status" >&2; exit 2 ;;
esac
