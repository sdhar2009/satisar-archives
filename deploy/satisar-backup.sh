#!/usr/bin/env bash
#
# Satisar Archives — online database backup.
#
# Both SQLite databases are copied with SQLite's own backup API, which takes a
# consistent snapshot even while the site is serving requests (WAL mode makes
# this safe). Each copy is then integrity-checked, and old copies are pruned.
#
# Usage (no arguments; configure with environment variables):
#     ./satisar-backup.sh
#
#     SATISAR_DATA_DIR  where the live databases are   (default /var/lib/satisar)
#     BACKUP_DIR        where copies are written       (default /var/backups/satisar)
#     BACKUP_KEEP       daily copies to keep per file  (default 14)
#     PYTHON            interpreter to use             (default python3)
#
# Exit status: 0 when every database was copied and verified, 1 otherwise, so a
# systemd timer or cron job can alert on failure.
#
set -euo pipefail

DATA_DIR="${SATISAR_DATA_DIR:-/var/lib/satisar}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/satisar}"
KEEP="${BACKUP_KEEP:-14}"
PYTHON="${PYTHON:-python3}"
STAMP="$(date -u +%Y-%m-%dT%H-%M-%SZ)"

DATABASES=(community contributions)
FAILED=0

if [ ! -d "$DATA_DIR" ]; then
  echo "backup: data directory not found: $DATA_DIR" >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR" 2>/dev/null || true

echo "backup: $DATA_DIR -> $BACKUP_DIR (stamp $STAMP, keeping $KEEP copies)"

for db in "${DATABASES[@]}"; do
  src="$DATA_DIR/$db.db"
  if [ ! -f "$src" ]; then
    echo "  skip  $db.db (not present yet)"
    continue
  fi
  dest="$BACKUP_DIR/$db-$STAMP.db"

  if ! "$PYTHON" - "$src" "$dest" <<'PY'
import sqlite3
import sys

source_path, dest_path = sys.argv[1], sys.argv[2]
source = sqlite3.connect(source_path)
target = sqlite3.connect(dest_path)
try:
    with target:
        source.backup(target)          # consistent snapshot, safe while serving
    result = target.execute("pragma integrity_check").fetchone()[0]
finally:
    target.close()
    source.close()

name = dest_path.rsplit("/", 1)[-1]
print(f"  copy  {name}: {result}")
sys.exit(0 if result == "ok" else 1)
PY
  then
    echo "  FAIL  $db.db did not verify" >&2
    rm -f "$dest"
    FAILED=1
    continue
  fi

  # Prune only this database's own older copies, so a pair always stays aligned.
  if [ "$KEEP" -gt 0 ]; then
    ls -1t "$BACKUP_DIR/$db-"*.db 2>/dev/null \
      | tail -n +"$((KEEP + 1))" \
      | while read -r old; do
          echo "  prune $(basename "$old")"
          rm -f "$old"
        done
  fi
done

if [ "$FAILED" -ne 0 ]; then
  echo "backup: finished WITH FAILURES" >&2
  exit 1
fi

echo "backup: done. Copy $BACKUP_DIR somewhere off this machine as well."
echo "backup: restore = stop satisar.service, put the .db file in $DATA_DIR as"
echo "        community.db / contributions.db, then start the service again."
