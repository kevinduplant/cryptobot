#!/usr/bin/env bash
# Consistent online backup of every trades database (dryrun, live), keeping the last
# 14 copies of each.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
OUT_DIR="$REPO_DIR/user_data/backups"
mkdir -p "$OUT_DIR"

STAMP="$(date +%Y%m%d-%H%M%S)"
for MODE in dryrun live; do
  DB="$REPO_DIR/user_data/tradesv3.$MODE.sqlite"
  [ -f "$DB" ] || continue

  # Dry-run backups keep their historical name, without the mode.
  PREFIX="tradesv3"
  [ "$MODE" = "dryrun" ] || PREFIX="tradesv3.$MODE"

  # sqlite3 .backup is safe while the bot writes; plain cp is not.
  sqlite3 "$DB" ".backup '$OUT_DIR/$PREFIX-$STAMP.sqlite'"
  gzip "$OUT_DIR/$PREFIX-$STAMP.sqlite"

  ls -1t "$OUT_DIR/$PREFIX"-*.sqlite.gz | tail -n +15 | xargs -r rm --
  echo "backup ok: $PREFIX-$STAMP.sqlite.gz"
done
