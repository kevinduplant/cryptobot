#!/usr/bin/env bash
# Consistent online backup of the trades database, keeping the last 14 copies.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DB="$REPO_DIR/user_data/tradesv3.dryrun.sqlite"
OUT_DIR="$REPO_DIR/user_data/backups"
mkdir -p "$OUT_DIR"

[ -f "$DB" ] || { echo "no database yet: $DB"; exit 0; }

STAMP="$(date +%Y%m%d-%H%M%S)"
# sqlite3 .backup is safe while the bot writes; plain cp is not.
sqlite3 "$DB" ".backup '$OUT_DIR/tradesv3-$STAMP.sqlite'"
gzip "$OUT_DIR/tradesv3-$STAMP.sqlite"

ls -1t "$OUT_DIR"/tradesv3-*.sqlite.gz | tail -n +15 | xargs -r rm --
echo "backup ok: tradesv3-$STAMP.sqlite.gz"
