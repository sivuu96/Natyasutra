#!/usr/bin/env bash
# Puts a backup from db_backup.sh back as the admin app's database: everything done since the backup
# is gone (orders, edits, sign-ups, admins added). Pictures uploaded since stay in S3 but are no longer
# used; nothing already in S3 is touched.
#
# Usage, as root (sudo -i):
#   bash /opt/natyasutra/src/infra/ec2/db_restore.sh            what would change (changes nothing)
#   bash /opt/natyasutra/src/infra/ec2/db_restore.sh --apply    restore the latest backup
#   ... --apply natyasutra-<when>.sql.gz                         restore an older one
#
# With --apply: stops the app, removes every table, loads the backup, applies any schema files added
# to the code since (db/migrate.py), checks every table against the backup's fingerprint, and starts
# the app again. Don't deploy while it runs.
set -euo pipefail
# shellcheck source=/dev/null
. "$(dirname "$0")/db_common.sh"

APPLY=false
NAME=latest.sql.gz
for arg in "$@"; do
  case $arg in
    --apply) APPLY=true ;;
    *) NAME=$(basename "$arg") ;;
  esac
done
DUMP=$BACKUP_DIR/$NAME
PRINT=$BACKUP_DIR/${NAME%.sql.gz}.fingerprint
if [[ ! -r $DUMP || ! -r $PRINT ]]; then
  echo "No backup $DUMP (with its .fingerprint). Backups here:" >&2
  ls -l "$BACKUP_DIR" >&2 || true
  exit 1
fi
TAKEN=$(basename "$(readlink -f "$DUMP")")

fingerprint > "$WORK/now"
changed=$(diff <(cut -f1 "$PRINT") <(cut -f1 "$WORK/now") | grep -c '^[<>]' || true)
differ=$(join -t $'\t' "$PRINT" "$WORK/now" | awk -F'\t' '$2 != $4 || $3 != $5' | cut -f1)
echo "Backup: $TAKEN, $(wc -l < "$PRINT") tables."
echo "Database $DB now: $(wc -l < "$WORK/now") tables; $changed tables added or removed since the backup."
if [[ -n $differ ]]; then
  echo "Tables whose rows changed since the backup ($(echo "$differ" | wc -l)):"
  echo "$differ" | sed 's/^/  /'
else
  echo "No table's rows changed since the backup."
fi

if ! $APPLY; then
  echo "Nothing changed. Run again with --apply to put the backup back."
  exit 0
fi

stop_app
trap 'start_app; rm -rf "$WORK"' EXIT

drops=$(tables | sed 's/.*/`&`/' | paste -sd, -)
if [[ -n $drops ]]; then
  sql "SET FOREIGN_KEY_CHECKS = 0; DROP TABLE $drops; SET FOREIGN_KEY_CHECKS = 1"
fi
gunzip -c "$DUMP" | mysql --defaults-extra-file="$WORK/my.cnf" "$DB"
echo "Loaded the backup."

# Schema files added since the backup (the code moved on during testing) are applied again.
(cd "$SRC" && DATABASE_URL="$MIGRATE_DATABASE_URL" "$PYTHON" db/migrate.py)

fingerprint > "$WORK/after"
if cmp -s "$PRINT" "$WORK/after"; then
  echo "Restored: all $(wc -l < "$PRINT") tables match the backup exactly."
else
  echo "Restored, but these tables differ from the backup (expected only where a newer schema file changed them):"
  { diff "$PRINT" "$WORK/after" || true; } | grep '^[<>]' | cut -c3- | cut -f1 | sort -u | sed 's/^/  /'
fi
