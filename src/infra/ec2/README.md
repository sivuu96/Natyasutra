# Admin app on EC2 with RDS MySQL

This is the deployment guide for the admin app (`src/admin`) and the database
(`src/db`). The target is MySQL 8.4 with InnoDB and utf8mb4, hosted on Amazon RDS.
The app runs on an EC2 instance behind nginx, with TLS from Let's Encrypt.

The steps are in the order they must run. Steps 1 to 6 are done once per environment. New
versions are deployed by GitHub Actions (or by hand), as described at the end.

## Environments

| Environment | Git branch | GitHub environment | Suggested host |
|---|---|---|---|
| Dev | `v1` | `admin-dev` | `admin-dev.your-domain.example` |
| Production | `main` | `admin-production` | `admin.your-domain.example` |

Each environment has its own VPC (or AWS account), RDS instance, EC2 instance, settings files,
`SECRET_KEY` and database passwords. Nothing is shared between them. For dev, smaller settings
are fine: single-AZ RDS, 7 days of backups, deletion protection optional, and no NAT gateway
(nothing in the private subnets needs the internet). Add `-dev` to the names.

## What runs where

| Piece | Where | Notes |
|---|---|---|
| Admin app (FastAPI) | EC2, port 8000 on localhost | Started by systemd |
| nginx with TLS | EC2, ports 80 and 443 | Proxies to the app, rate-limits sign-in |
| MySQL 8.4 | RDS, private subnet | Only the EC2 security group can reach it. TLS on. |
| Email | Brevo SMTP relay (free plan, 300 emails a day) | Sends the 6-digit sign-in codes |
| Legacy data | A separate MySQL schema, used once | Loaded from `studio/existing-app/db.sql` |

## Before you start

- **Each environment runs its own branch.** The dev instance clones `v1` and production
  clones `main` (step 2). The deploy workflow follows the same mapping.
- **The legacy dump holds personal data** (emails, a password column, phone numbers,
  addresses and IP addresses). It is read from the clone in step 4. Drop `natya_legacy`
  once the load is checked. If the repository is ever made private, the instance needs a
  read-only deploy key to clone it (step 2).
- **Sign-in codes need a sender on your own domain.** Add the domain in Brevo and publish its
  SPF and DKIM records. A gmail.com sender fails DMARC through Brevo.

## 1. Network and database

1. A VPC with two public subnets (EC2) and two private subnets (RDS).
2. Security group `sg-app`: inbound 80 and 443 from the internet. No SSH: use Session Manager
   (step 2). If you must open 22, allow your office IP only.
3. Security group `sg-db`: inbound 3306 from `sg-app` only. Nothing else.
4. RDS MySQL **8.4** (8.0 is out of standard support), `db.t4g.micro` to start, storage
   autoscaling on, automated backups for 14 days, deletion protection on. Note the master
   user's password: it is needed once, in step 3.

## 2. The EC2 instance

1. Ubuntu 24.04 LTS, `t3.small`, in a public subnet with `sg-app`.
2. An instance profile (IAM role) with the AWS managed policy `AmazonSSMManagedInstanceCore`.
   This gives you a shell through Session Manager without SSH, and lets the deploy workflow
   run `deploy.sh`.
3. An Elastic IP, so the DNS record does not change when the instance restarts.

Open a shell with Session Manager (EC2 console, Connect, Session Manager), then:

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip nginx certbot git curl mysql-client
sudo useradd --system --create-home --shell /usr/sbin/nologin natya
sudo git clone -b v1 https://github.com/sivuu96/Natyasutra.git /opt/natyasutra   # dev; main for production
sudo chown -R natya:natya /opt/natyasutra
sudo -u natya python3 -m venv /opt/natyasutra/src/admin/.venv
sudo -u natya /opt/natyasutra/src/admin/.venv/bin/pip install -r /opt/natyasutra/src/admin/requirements.txt
```

If the repository is private: create a key with `sudo -u natya ssh-keygen -t ed25519`, add
`/home/natya/.ssh/id_ed25519.pub` as a read-only deploy key in GitHub (repository settings,
Deploy keys), and clone `git@github.com:sivuu96/Natyasutra.git` instead.

Download the RDS certificate bundle, used for TLS to the database:

```bash
sudo curl -o /etc/ssl/certs/rds-global-bundle.pem \
  https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem
```

## 3. Database users and settings

Create the database and the two users. RDS is only reachable from the instance, so run this
there, as the RDS master user:

```bash
mysql --ssl-ca=/etc/ssl/certs/rds-global-bundle.pem -h your-db-host -u admin -p
```

```sql
CREATE DATABASE natyasutra CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE natya_legacy CHARACTER SET utf8mb4;

-- Changes the schema. Used by db/migrate.py, db/migrate_legacy.py and deploy.sh.
CREATE USER 'natya_migrate'@'%' IDENTIFIED BY 'a-long-random-password' REQUIRE SSL;
GRANT ALL ON natyasutra.* TO 'natya_migrate'@'%';
GRANT ALL ON natya_legacy.* TO 'natya_migrate'@'%';

-- The app. Reads and writes rows, nothing else.
CREATE USER 'natya_app'@'%' IDENTIFIED BY 'another-long-random-password' REQUIRE SSL;
GRANT SELECT, INSERT, UPDATE, DELETE ON natyasutra.* TO 'natya_app'@'%';
```

Create the two settings files from the examples, then lock them down:

```bash
sudo cp /opt/natyasutra/src/infra/ec2/admin.env.example /etc/natyasutra-admin.env
sudo cp /opt/natyasutra/src/infra/ec2/migrate.env.example /etc/natyasutra-migrate.env
sudo nano /etc/natyasutra-admin.env     # database (natya_app), SECRET_KEY, Brevo SMTP, sender
sudo nano /etc/natyasutra-migrate.env   # database (natya_migrate)
sudo chown natya:natya /etc/natyasutra-admin.env /etc/natyasutra-migrate.env
sudo chmod 600 /etc/natyasutra-admin.env /etc/natyasutra-migrate.env
```

- Generate `SECRET_KEY` with `openssl rand -hex 32`. Do not reuse it anywhere else. Changing
  it signs everyone out and invalidates pending codes.
- Keep the double quotes around values with spaces or `<` `>` (such as `SMTP_FROM`). Both
  systemd and bash read these files, and bash breaks on those characters without quotes.
- URL-encode special characters in the database passwords (for example `@` becomes `%40`).
- The app only loads `/etc/natyasutra-admin.env`, so it never holds the migration password.

## 4. Schema and legacy data (once)

```bash
sudo -u natya bash -c '
  set -a; . /etc/natyasutra-migrate.env; set +a
  cd /opt/natyasutra/src
  DATABASE_URL="$MIGRATE_DATABASE_URL" admin/.venv/bin/python db/migrate.py'
```

This applies `db/ddl/001_auth.sql`, `002_content.sql` and `003_seed.sql` in order. Re-running
is safe: applied files are skipped. MySQL commits each `CREATE TABLE` at once, so if a file
fails halfway, drop the tables it created before running it again.

Load the legacy dump into its own schema, then migrate it:

```bash
mysql --ssl-ca=/etc/ssl/certs/rds-global-bundle.pem -h your-db-host -u natya_migrate -p \
  natya_legacy < /opt/natyasutra/studio/existing-app/db.sql

sudo -u natya bash -c '
  set -a; . /etc/natyasutra-migrate.env; set +a
  cd /opt/natyasutra/src
  DATABASE_URL="$MIGRATE_DATABASE_URL" \
    admin/.venv/bin/python db/migrate_legacy.py --report /home/natya/migration-report.json'
```

This needs `LEGACY_DATABASE_URL` in `/etc/natyasutra-migrate.env` (see the example file).
The load refuses to run if the target already holds migrated accounts, and it runs in one
transaction: a failure leaves nothing behind.

Read the report before go-live. It lists every excluded row, every held row, and every row
that needs review. The business decisions behind those lists are in
`studio/docs/content-model.md`.

The legacy load is the only step that creates admin accounts: the `tb_admin` superadmin, and
the staff in `SEED_ADMINS` in `db/migrate_legacy.py`. If you ever start without it, add the
first superadmin with SQL (`usr_accounts` row with `status = 'active'`, then a
`usr_account_roles` row with `role = 'superadmin'`).

When the load is right, drop the legacy schema and remove `LEGACY_DATABASE_URL` from
`/etc/natyasutra-migrate.env`. The schema holds personal data (emails and login records),
which should not stay on a server longer than needed:

```sql
DROP DATABASE natya_legacy;
```

## 5. TLS certificate, nginx and the service

Point DNS for the admin host (for example `admin.your-domain.example`) at the Elastic IP.
If the domain is on Cloudflare, use a DNS-only (grey cloud) record. With the orange-cloud
proxy, every request comes from a Cloudflare address, so the sign-in rate limit would apply
to everyone at once (see "Putting Cloudflare in front" below).

Get the certificate first. nginx will not load the admin config until the certificate exists.
Ubuntu's default nginx site serves `/var/www/html` on port 80, which answers the challenge:

```bash
HOST=admin.your-domain.example
sudo certbot certonly --webroot -w /var/www/html -d "$HOST" \
  --deploy-hook "systemctl reload nginx"
```

Then install the site and the service:

```bash
sudo cp /opt/natyasutra/src/infra/ec2/nginx-admin.conf /etc/nginx/sites-available/natyasutra-admin
sudo sed -i "s/admin.example.org/$HOST/g" /etc/nginx/sites-available/natyasutra-admin
sudo ln -s /etc/nginx/sites-available/natyasutra-admin /etc/nginx/sites-enabled/
sudo rm /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx

sudo cp /opt/natyasutra/src/infra/ec2/natyasutra-admin.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now natyasutra-admin
```

Renewals use the same webroot, which the admin site still serves on port 80. Check them with
`sudo certbot renew --dry-run`.

Let `natya` restart the service, which `deploy.sh` needs. Create `/etc/sudoers.d/natya` with
`sudo visudo -f /etc/sudoers.d/natya`:

```
natya ALL=(root) NOPASSWD: /usr/bin/systemctl restart natyasutra-admin, /usr/bin/systemctl --no-pager status natyasutra-admin
```

## 6. First sign-in

Sign in at `https://your-admin-host/login` with the superadmin's email address. A 6-digit
code arrives by email. Use it within 10 minutes.

Then open **Who can sign in** and add anyone else who should have access. Keep at least two
superadmins, so no one is locked out.

## Deploying new versions

**Automatically.** `.github/workflows/deploy.yml` runs on every push to `v1` (deploys to the
GitHub environment `admin-dev`) and to `main` (deploys to `admin-production`). It runs CI first, then uses
Session Manager to run `deploy.sh` on that environment's instance with the tested commit, then
checks the public sign-in page. You can also run it by hand from the Actions tab, from `v1`
or `main`.

Set up each environment once:

1. In GitHub: Settings, Environments, New environment, named `admin-dev` (or `admin-production`).
   Under Deployment branches and tags, choose "Selected branches and tags" and allow only
   `v1` (or only `main`). For `admin-production`, also add yourself as a required reviewer.
2. In AWS: IAM, Identity providers, add an OpenID Connect provider, once per AWS account:
   URL `https://token.actions.githubusercontent.com`, audience `sts.amazonaws.com`.
3. In AWS: an IAM role, for example `natyasutra-dev-github-deploy`, with a custom trust policy
   for that provider. GitHub sets the token's `sub` claim to the environment, not the branch,
   so the condition names the environment:

   ```json
   "Condition": {
     "StringEquals": {
       "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
       "token.actions.githubusercontent.com:sub": "repo:sivuu96/Natyasutra:environment:admin-dev"
     }
   }
   ```

   Use `environment:admin-production` for the production role. Give the role an inline policy with:
   - `ssm:SendCommand` on `arn:aws:ssm:REGION::document/AWS-RunShellScript` and on
     `arn:aws:ec2:REGION:ACCOUNT_ID:instance/INSTANCE_ID`.
   - `ssm:GetCommandInvocation` on `*`.
4. In the GitHub environment, add:

| Name | Kind | Value |
|---|---|---|
| `AWS_DEPLOY_ROLE_ARN` | secret | The role from point 3 |
| `AWS_REGION` | variable | The instance's region |
| `EC2_INSTANCE_ID` | variable | For example `i-0123456789abcdef0` |
| `ADMIN_PUBLIC_URL` | variable | For example `https://admin-dev.your-domain.example`, no trailing slash |

If a variable is missing, the deploy stops at its first step and names what to add.

**By hand**, from a Session Manager shell:

```bash
sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh origin/v1     # dev: latest v1
sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh origin/main   # production: latest main
sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh <commit>      # a specific commit
```

The script checks out the commit, updates the packages, applies new schema files as
`natya_migrate`, restarts the service, and fails if the app does not answer within
20 seconds. To roll back, run it with the previous commit. Schema files are not undone:
write a new one that reverses the change.

## Putting Cloudflare in front (optional)

Cloudflare Zero Trust Access in front of the admin host is the strongest protection against
code guessing and email flooding: only people you list can reach the sign-in page at all.
If you turn on the orange-cloud proxy:

- Set SSL/TLS to Full (strict). The Let's Encrypt certificate stays valid.
- Tell nginx the real client address, so the rate limit and the login log see visitors and
  not Cloudflare. Add `set_real_ip_from` lines for Cloudflare's published IP ranges and
  `real_ip_header CF-Connecting-IP;` to the admin server block.
- Restrict `sg-app` to Cloudflare's IP ranges.

## Checks

- `curl -I https://your-admin-host/login` returns 200 with `Strict-Transport-Security` set.
- Ten quick requests in a row to `/login` return 429 from about the seventh on.
- Signing in with a wrong code shows the same message as a code that expired.
- A real code reaches the inbox, not spam.
- `journalctl -u natyasutra-admin` shows no tracebacks. It should not contain PINs or
  passwords. In production the PIN is never logged, only emailed.

## Backups and recovery

- RDS automated backups, 14 days. Test a restore once before go-live.
- The legacy migration is a one-off. If it has to be redone, restore an empty database first.
