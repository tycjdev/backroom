#!/bin/sh
# Restore Backroom from a backup made by backup.sh. This replaces everything in the database.
#
#   ./deploy/restore.sh backups/backroom-20270105-020000.dump
#
# Backroom stops while it restores and starts again afterwards. If the backup is from an older
# version, the web service upgrades the schema as it starts.
set -eu

file="${1:-}"
if [ -z "$file" ] || [ ! -f "$file" ]; then
  echo "Usage: $0 path/to/backroom-YYYYmmdd-HHMMSS.dump" >&2
  exit 2
fi

PG_EXEC="${PG_EXEC:-docker compose exec -T db}"
DB_USER="${DB_USER:-backroom}"
DB_NAME="${DB_NAME:-backroom}"
COMPOSE="${COMPOSE:-docker compose}"
MANAGE_SERVICES="${MANAGE_SERVICES:-yes}"

# shellcheck disable=SC2086
$PG_EXEC pg_restore --list < "$file" > /dev/null || { echo "That file isn't a readable Backroom backup." >&2; exit 1; }

if [ "${ASSUME_YES:-no}" != "yes" ]; then
  printf 'This replaces everything in the "%s" database with %s. Type RESTORE to go on: ' "$DB_NAME" "$file"
  read -r answer
  [ "$answer" = "RESTORE" ] || { echo "Nothing changed."; exit 1; }
fi

if [ "$MANAGE_SERVICES" = "yes" ]; then
  $COMPOSE stop web worker
fi

# shellcheck disable=SC2086
$PG_EXEC psql -U "$DB_USER" -d postgres -v ON_ERROR_STOP=1 -q \
  -c "set client_min_messages = warning;" \
  -c "select pg_terminate_backend(pid) from pg_stat_activity where datname = '$DB_NAME' and pid <> pg_backend_pid();" \
  -c "drop database if exists \"$DB_NAME\";" \
  -c "create database \"$DB_NAME\" owner \"$DB_USER\";" > /dev/null
# shellcheck disable=SC2086
$PG_EXEC pg_restore -U "$DB_USER" -d "$DB_NAME" --no-owner --exit-on-error < "$file"

if [ "$MANAGE_SERVICES" = "yes" ]; then
  $COMPOSE start web worker
fi
echo "Restored $file."
