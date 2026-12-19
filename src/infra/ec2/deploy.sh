#!/usr/bin/env bash
# Deploys a version of the admin app, and of the site API and website once they are set up, on the EC2 instance.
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

# Waits for a service to answer, so a broken release fails the deploy instead of passing silently.
wait_for() {  # <name> <url> <unit>
  for _ in $(seq 1 30); do
    if curl --silent --fail --output /dev/null "$2"; then
      echo "$1 is up."
      return 0
    fi
    sleep 1
  done
  echo "$1 did not start. Recent log:" >&2
  sudo systemctl --no-pager status "$3" >&2 || true
  exit 1
}

sudo systemctl restart natyasutra-admin
wait_for "The admin app" http://127.0.0.1:8000/login natyasutra-admin

# The public site (README.md, step 9). Skipped until its services are installed, so the admin deploys as before
# until the site is set up.
if [[ -f /etc/systemd/system/natyasutra-site-api.service ]]; then
  # It runs in the admin's venv, installed above.
  sudo systemctl restart natyasutra-site-api
  wait_for "The site API" http://127.0.0.1:8100/api/health natyasutra-site-api
fi

if [[ -f /etc/systemd/system/natyasutra-web.service ]]; then
  cd "$SRC/web"
  # npm ci only when the lock file changed: it is the slowest part on a small instance.
  LOCK_HASH=$(sha256sum package-lock.json | cut -d' ' -f1)
  if [[ ! -f node_modules/.lock-hash || $(cat node_modules/.lock-hash) != "$LOCK_HASH" ]]; then
    npm ci --no-audit --no-fund --loglevel=error
    echo "$LOCK_HASH" > node_modules/.lock-hash
  fi
  # The website is stopped while it builds: the build replaces .next, and a t3.micro needs the memory for it.
  # If the build fails the site stays down and the deploy fails; deploying a good commit brings it back.
  sudo systemctl stop natyasutra-web
  NEXT_TELEMETRY_DISABLED=1 NODE_OPTIONS=--max-old-space-size=1536 npm run build
  sudo systemctl start natyasutra-web
  wait_for "The website" http://127.0.0.1:3000/ natyasutra-web
fi
