#!/bin/sh
# Back up Backroom: one compressed Postgres dump holds everything, attachments included.
#
#   ./deploy/backup.sh                 writes backups/backroom-YYYYmmdd-HHMMSS.dump
#   BACKUP_DIR=/srv/backups KEEP_DAYS=30 ./deploy/backup.sh
#
# Run it from the folder with docker-compose.yml. Put it in cron for a nightly copy, and copy the
# backups folder somewhere off this machine: a backup on the same disk dies with the disk.
set -eu

BACKUP_DIR="${BACKUP_DIR:-./backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"
PG_EXEC="${PG_EXEC:-docker compose exec -T db}"   # how to reach the Postgres tools
DB_USER="${DB_USER:-backroom}"
DB_NAME="${DB_NAME:-backroom}"

mkdir -p "$BACKUP_DIR"
stamp="$(date +%Y%m%d-%H%M%S)"
out="$BACKUP_DIR/backroom-$stamp.dump"
tmp="$out.partial"

# shellcheck disable=SC2086  # PG_EXEC is a command prefix on purpose
$PG_EXEC pg_dump -U "$DB_USER" -d "$DB_NAME" --format=custom --compress=6 --no-owner > "$tmp"

# A dump that can't be listed is no backup. Check it before keeping it.
# shellcheck disable=SC2086
if ! $PG_EXEC pg_restore --list < "$tmp" > /dev/null; then
  rm -f "$tmp"
  echo "Backup failed: the dump couldn't be read back." >&2
  exit 1
fi
mv "$tmp" "$out"
size="$(du -h "$out" | cut -f1)"
echo "Saved $out ($size)"

# Keep the last KEEP_DAYS days. Never deletes the one just made.
find "$BACKUP_DIR" -maxdepth 1 -name 'backroom-*.dump' -type f -mtime +"$KEEP_DAYS" ! -name "$(basename "$out")" -print -delete \
  | sed 's/^/Removed old backup /'
