# Admin app on EC2 with RDS MySQL

This is the deployment guide for the admin app (`src/admin`) and the database
(`src/db`). The target is MySQL 8.0 with InnoDB and utf8mb4, hosted on Amazon RDS.
The app runs on an EC2 instance behind nginx, with TLS from Let's Encrypt.

## What runs where

| Piece | Where | Notes |
|---|---|---|
| Admin app (FastAPI) | EC2, port 8000 on localhost | Started by systemd |
| nginx with TLS | EC2, ports 80 and 443 | Proxies to the app |
| MySQL 8 | RDS, private subnet | Only the EC2 security group can reach it |
| Email | Brevo SMTP relay (free plan) | Sends the 6-digit sign-in codes |
| Legacy data | A separate MySQL schema, used once | Loaded from `studio/existing-app/db.sql` |

## 1. Network and database

1. VPC with two public subnets (EC2 and the load balancer if you add one) and two private subnets (RDS).
2. Security group `sg-app`: inbound 80 and 443 from the internet, 22 from your office IP only.
3. Security group `sg-db`: inbound 3306 from `sg-app` only. Nothing else.
4. RDS MySQL 8.0, `db.t4g.micro` to start, storage autoscaling on, automated backups for 14 days,
   deletion protection on. Create the database `natyasutra` with `utf8mb4` and `utf8mb4_0900_ai_ci`.
5. Create two database users:
   - `natya_migrate`: schema changes, used only by `db/migrate.py` and `db/migrate_legacy.py`.
   - `natya_app`: `SELECT, INSERT, UPDATE, DELETE` on `natyasutra.*`. This is what the app uses.

## 2. The EC2 instance

```bash
# Ubuntu 24.04 LTS, t3.small to start
sudo apt update && sudo apt install -y python3-venv python3-pip nginx certbot python3-certbot-nginx git
sudo useradd --system --create-home --shell /usr/sbin/nologin natya
sudo git clone https://github.com/sivuu96/Natyasutra.git /opt/natyasutra   # or your fork
sudo chown -R natya:natya /opt/natyasutra
sudo -u natya python3 -m venv /opt/natyasutra/src/admin/.venv
sudo -u natya /opt/natyasutra/src/admin/.venv/bin/pip install -r /opt/natyasutra/src/admin/requirements.txt
```

Create the settings file from the example, then lock it down:

```bash
sudo cp /opt/natyasutra/src/infra/ec2/admin.env.example /etc/natyasutra-admin.env
sudo nano /etc/natyasutra-admin.env        # fill in the database, SECRET_KEY and Brevo SMTP values
sudo chmod 600 /etc/natyasutra-admin.env
sudo chown natya:natya /etc/natyasutra-admin.env
```

Generate `SECRET_KEY` with `openssl rand -hex 32`. Do not reuse it anywhere else. Changing it signs
everyone out and invalidates pending codes.

## 3. Create the schema

```bash
cd /opt/natyasutra/src
set -a; . /etc/natyasutra-admin.env; set +a
DATABASE_URL="mysql+pymysql://natya_migrate:PASSWORD@your-db-host:3306/natyasutra?charset=utf8mb4" \
  admin/.venv/bin/python db/migrate.py
```

This applies `db/ddl/001_auth.sql`, `002_content.sql` and `003_seed.sql` in order. Re-running is safe:
applied files are skipped.

## 4. Load the legacy data (once)

The legacy CodeIgniter database is the dump `studio/existing-app/db.sql`.

```bash
# On a machine with the mysql client, load the dump into its own schema.
mysql -h your-db-host -u natya_migrate -p -e "CREATE DATABASE natya_legacy CHARACTER SET utf8mb4;"
mysql -h your-db-host -u natya_migrate -p natya_legacy < studio/existing-app/db.sql

# Then migrate. This refuses to run if the target already holds migrated accounts.
cd /opt/natyasutra/src
LEGACY_DATABASE_URL="mysql+pymysql://natya_migrate:PASSWORD@your-db-host:3306/natya_legacy?charset=utf8mb4" \
DATABASE_URL="mysql+pymysql://natya_migrate:PASSWORD@your-db-host:3306/natyasutra?charset=utf8mb4" \
  admin/.venv/bin/python db/migrate_legacy.py --report migration-report.json
```

Read `migration-report.json` before go-live. It lists every excluded row, every held row, and every
row that needs review. The business decisions behind those lists are in `studio/docs/content-model.md`.

After a successful load, drop `natya_legacy`. It holds personal data (emails and login records),
which should not stay on a server longer than needed.

## 5. Service and proxy

```bash
sudo cp /opt/natyasutra/src/infra/ec2/natyasutra-admin.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now natyasutra-admin

sudo cp /opt/natyasutra/src/infra/ec2/nginx-admin.conf /etc/nginx/sites-available/natyasutra-admin
sudo ln -s /etc/nginx/sites-available/natyasutra-admin /etc/nginx/sites-enabled/
sudo sed -i 's/admin.example.org/your.real.host/g' /etc/nginx/sites-available/natyasutra-admin
sudo certbot --nginx -d your.real.host
sudo nginx -t && sudo systemctl reload nginx
```

## 6. First sign-in

The superadmin is the single row migrated from `tb_admin`. Sign in at `https://your.real.host/login`
with that email address. A 6-digit code arrives by email. Use it within 10 minutes.

Then open **Who can sign in** and add anyone else who should have access. Keep at least two
superadmins, so no one is locked out.

## Deploying new versions

```bash
sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh
```

The script pulls the code, updates the packages, applies new schema files, and restarts the service.
It needs a sudo rule for `natya` to restart `natyasutra-admin`, for example in `/etc/sudoers.d/natya`:

```
natya ALL=(root) NOPASSWD: /bin/systemctl restart natyasutra-admin, /bin/systemctl --no-pager status natyasutra-admin
```

## Checks

- `curl -I https://your.real.host/login` returns 200 with `Strict-Transport-Security` set.
- Signing in with a wrong code shows the same message as a code that expired.
- `journalctl -u natyasutra-admin` shows no tracebacks. It should not contain PINs or passwords. In
  production the PIN is never logged, only emailed.

## Backups and recovery

- RDS automated backups, 14 days. Test a restore once before go-live.
- The migration is a one-off. If it has to be redone, restore an empty database first.
