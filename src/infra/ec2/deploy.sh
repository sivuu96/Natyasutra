#!/usr/bin/env bash
# Run on the EC2 instance to deploy a new version of the admin app.
# Usage: sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh
set -euo pipefail

APP=/opt/natyasutra
SRC=$APP/src

cd "$APP"
git pull --ff-only

cd "$SRC/admin"
.venv/bin/pip install --quiet -r requirements.txt

# Schema changes are applied once each, and recorded in schema_migrations.
set -a; . /etc/natyasutra-admin.env; set +a
cd "$SRC"
"$SRC/admin/.venv/bin/python" db/migrate.py

# Restart the app (run as root or with sudo rights for this unit).
sudo systemctl restart natyasutra-admin
sudo systemctl --no-pager status natyasutra-admin | head -5
