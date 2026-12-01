#!/usr/bin/env bash
# Deploys a version of the admin app on the EC2 instance.
#
# Usage: sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh <git-ref>
#   origin/v1 on dev, origin/main on production, or a commit. There is no default, so the
#   dev instance can't deploy production's branch by accident. The GitHub deploy workflow
#   passes the exact commit it tested.
#
# Needs /etc/natyasutra-migrate.env (MIGRATE_DATABASE_URL) and the sudo rule in README.md.
set -euo pipefail

if [[ $# -ne 1 ]]; then
  echo "Usage: $0 <git-ref>   (origin/v1 on dev, origin/main on production, or a commit)" >&2
  exit 2
fi

APP=/opt/natyasutra
SRC=$APP/src
REF=$1
MIGRATE_ENV=/etc/natyasutra-migrate.env

cd "$APP"
git fetch --quiet origin
git checkout --quiet --detach "$REF"
echo "Deploying $(git rev-parse --short HEAD)"

"$SRC/admin/.venv/bin/pip" install --quiet -r "$SRC/admin/requirements.txt"

# Schema changes are applied once each, and recorded in schema_migrations. This needs the
# migration user: the app's own user can only read and write rows.
if [[ ! -r $MIGRATE_ENV ]]; then
  echo "Cannot read $MIGRATE_ENV. See src/infra/ec2/README.md, step 3." >&2
  exit 1
fi
set -a
# shellcheck source=/dev/null
. "$MIGRATE_ENV"
set +a
cd "$SRC"
DATABASE_URL="$MIGRATE_DATABASE_URL" "$SRC/admin/.venv/bin/python" db/migrate.py

sudo systemctl restart natyasutra-admin

# Wait for the app to answer, so a broken release fails the deploy instead of passing silently.
for _ in $(seq 1 20); do
  if curl --silent --fail --output /dev/null http://127.0.0.1:8000/login; then
    echo "The admin app is up."
    exit 0
  fi
  sleep 1
done
echo "The admin app did not start. Recent log:" >&2
sudo systemctl --no-pager status natyasutra-admin >&2 || true
exit 1
