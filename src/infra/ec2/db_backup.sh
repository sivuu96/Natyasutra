#!/usr/bin/env bash
# Backs up the admin app's database, so it can be put back exactly with db_restore.sh (for example
# after a round of testing on dev).
#
# Usage, as root (sudo -i):  bash /opt/natyasutra/src/infra/ec2/db_backup.sh
#
# Writes to /var/backups/natyasutra, readable only by root (it holds customers' personal data):
#   natyasutra-<when>.sql.gz       every table, its rows and schema_migrations
#   natyasutra-<when>.fingerprint  each table's row count and checksum, to prove a restore
#   latest.sql.gz, latest.fingerprint  links to the newest pair
# The app is stopped for the few seconds it takes, so nothing changes half-way through.
set -euo pipefail
# shellcheck source=/dev/null
. "$(dirname "$0")/db_common.sh"

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
STAMP=$(date -u +%Y%m%d-%H%M%S)
DUMP=$BACKUP_DIR/natyasutra-$STAMP.sql.gz
PRINT=$BACKUP_DIR/natyasutra-$STAMP.fingerprint

stop_app
trap 'start_app; rm -rf "$WORK"' EXIT

mysqldump --defaults-extra-file="$WORK/my.cnf" --single-transaction --no-tablespaces --set-gtid-purged=OFF \
  --triggers --hex-blob "$DB" | gzip > "$DUMP.partial"
fingerprint > "$PRINT.partial"
mv "$DUMP.partial" "$DUMP"
mv "$PRINT.partial" "$PRINT"
ln -sfn "$(basename "$DUMP")" "$BACKUP_DIR/latest.sql.gz"
ln -sfn "$(basename "$PRINT")" "$BACKUP_DIR/latest.fingerprint"

echo "Backed up database $DB:"
echo "  $DUMP ($(du -h "$DUMP" | cut -f1))"
echo "  $(wc -l < "$PRINT") tables, $(awk -F'\t' '{s += $2} END {print s}' "$PRINT") rows"
