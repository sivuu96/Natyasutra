# Shared by db_backup.sh and db_restore.sh: settings, the database connection and the fingerprint.
# Not run on its own.
#
# The connection is the migration user's (MIGRATE_DATABASE_URL in /etc/natyasutra-migrate.env): it can
# read every table and rebuild them, so no master password is needed. Its password goes into a
# temporary option file readable only by root, never onto a command line.

MIGRATE_ENV=${MIGRATE_ENV:-/etc/natyasutra-migrate.env}
SRC=${SRC:-/opt/natyasutra/src}
PYTHON=${PYTHON:-$SRC/admin/.venv/bin/python}
BACKUP_DIR=${BACKUP_DIR:-/var/backups/natyasutra}
SERVICE=${SERVICE-natyasutra-admin}   # set to empty only where there is no service (a test machine)

if [[ $EUID -ne 0 ]]; then
  echo "Run this as root: sudo -i first." >&2
  exit 1
fi
if [[ ! -r $MIGRATE_ENV ]]; then
  echo "Cannot read $MIGRATE_ENV. See src/infra/ec2/README.md, step 3." >&2
  exit 1
fi
set -a
# shellcheck source=/dev/null
. "$MIGRATE_ENV"
set +a

umask 077
export LC_ALL=C
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

# The option file for mysql and mysqldump, and the database's name, from the URL.
DB=$("$PYTHON" - "$WORK/my.cnf" <<'PY'
import os, sys
from urllib.parse import parse_qs, unquote, urlsplit

url = urlsplit(os.environ["MIGRATE_DATABASE_URL"].replace("mysql+pymysql://", "mysql://", 1))
query = parse_qs(url.query)

def quoted(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'

lines = ["[client]", f"user={quoted(unquote(url.username or ''))}", f"password={quoted(unquote(url.password or ''))}",
         f"host={url.hostname}", f"port={url.port or 3306}", "default-character-set=utf8mb4"]
if "ssl_ca" in query:
    lines += [f"ssl-ca={query['ssl_ca'][0]}", "ssl-mode=VERIFY_CA"]
with open(sys.argv[1], "w") as f:
    f.write("\n".join(lines) + "\n")
print(url.path.lstrip("/"))
PY
)
if [[ -z $DB ]]; then
  echo "MIGRATE_DATABASE_URL names no database." >&2
  exit 1
fi

sql() {  # one statement, plain output, no column names
  mysql --defaults-extra-file="$WORK/my.cnf" -N -B "$DB" -e "$1"
}

tables() {
  sql "SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE' ORDER BY table_name"
}

# Every table's name, row count and checksum, one per line: equal fingerprints mean equal data.
fingerprint() {
  local names list counts
  names=$(tables)
  if [[ -z $names ]]; then
    return 0
  fi
  list=$(printf '`%s`,' $names)
  counts=$(printf "SELECT '%s', COUNT(*) FROM \`%s\` UNION ALL " $(for t in $names; do echo "$t $t"; done))
  join -t $'\t' \
    <(sql "${counts% UNION ALL }" | sort) \
    <(sql "CHECKSUM TABLE ${list%,}" | sed "s/^$DB\.//" | sort)
}

stop_app() {
  if [[ -n $SERVICE ]]; then
    systemctl stop "$SERVICE"
    echo "Stopped the admin app."
  fi
}

start_app() {
  if [[ -n $SERVICE ]]; then
    systemctl start "$SERVICE"
    echo "Started the admin app."
  fi
}
