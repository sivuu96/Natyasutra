# Admin app, site API and website on EC2 with RDS MySQL

This is the deployment guide for the admin app (`src/admin`) and the database
(`src/db`). The target is MySQL 8.4 with InnoDB and utf8mb4, hosted on Amazon RDS.
The app runs on an EC2 instance behind nginx, with TLS from Let's Encrypt.

The steps are in the order they must run. Steps 1 to 7 are done once per environment. New
versions are then deployed by GitHub Actions (or by hand), as described in "Deploying new
versions". The dev environment was built with exactly these steps; "The dev environment as
built" below records what exists.

## Environments

| Environment | Git branch | GitHub environment | Host | Status |
|---|---|---|---|---|
| Dev | `v1` | `admin-dev` | `admin-dev.natyasutraonline.com` | Running since 2026-12-03 |
| Production | `main` | `admin-production` | for example `admin.natyasutraonline.com` | Not built yet |

Each environment has its own RDS instance, EC2 instance, settings files, `SECRET_KEY`,
database passwords and deploy role. Nothing is shared between them. Production should follow
the same steps with `-prod` names (and preferably its own VPC), larger sizes where noted, and a
required reviewer on its GitHub environment.

## What runs where

| Piece | Where | Notes |
|---|---|---|
| Admin app (FastAPI, uvicorn) | EC2, `127.0.0.1:8000` | systemd service `natyasutra-admin`, user `natya` |
| nginx with TLS | EC2, ports 80 and 443 | Redirects HTTP to HTTPS, proxies to the app, rate-limits `/login` |
| MySQL 8.4 | RDS, private subnets, no public access | Only the app's security group can reach port 3306. TLS required for the app users |
| Email | Brevo SMTP relay (`smtp-relay.brevo.com:587`, free plan, 300 emails a day) | Sends the 6-digit sign-in codes |
| DNS | HostGator India (nameservers `dns1`–`dns4.hostgator.in`) | An `A` record per admin host. The domain's mail is Google Workspace (MX records), untouched |
| Legacy data | Loaded into dev once, December 2026 | The load scripts are in git under the tag `before-squash`. Drop `natya_legacy` if it is still there |
| Deploys | GitHub Actions → AWS Systems Manager → `deploy.sh` on the instance | No SSH and no stored AWS keys |

## Before you start

- **The AWS account is shared.** Account `Invis Private Ltd` also runs other systems (the
  original VPC and its servers and security groups). Create everything in our own VPC, tag it
  `Project = natyasutra-dev` (or `natyasutra-prod`), and never change resources without that
  tag. In every VPC drop-down, check that our VPC is selected: the console often pre-selects
  the old one.
- **Region: Asia Pacific (Singapore) `ap-southeast-1`.** The console may open in another
  region (it opened in `eu-north-1`). Check the top-right corner before creating anything.
- **Console permissions.** The IAM user needs to create VPC, EC2, RDS and IAM resources, and to
  use Session Manager. A "default" user with no policies cannot even open CloudShell.
- **Ignore "Free tier" labels.** The account is older than 12 months, so the free tier does
  not apply. The "Free tier" templates and badges only set defaults.
- **The old site's data holds personal data** (emails, phone numbers, addresses). It was loaded
  into dev once; drop any `natya_legacy` copy still on the server. If the repository is ever made
  private, the instance needs a read-only deploy key to clone it (step 3).
- **Sign-in codes need an authenticated sender.** For production, authenticate the domain in
  Brevo (step 7) and send from an address on it. A gmail.com sender works for testing but
  is flagged by Brevo ("Freemail domain is not recommended") and may land in spam.

## Cost (dev, Singapore, on-demand, running all month)

| Item | About |
|---|---|
| EC2 `t3.micro` | US$9.50 |
| EBS 20 GiB gp3 | US$2 |
| Public IPv4 (the Elastic IP) | US$3.60 |
| RDS `db.t4g.micro` single-AZ + 20 GiB gp3 | US$20 |
| **Total** | **about US$35 a month** |

No NAT gateway (about US$40 a month) and no VPC endpoints are needed: the instance reaches the
internet through its public IP, and nothing in the private subnets needs the internet. To save
money while nobody tests: stop the instance (you still pay for the disk and the IP), and stop
the database (Actions, Stop temporarily; RDS restarts it after 7 days).

## 1. Network

1. **VPC** (search `VPC`, Create VPC): **VPC and more**, name `natyasutra-dev`, `10.0.0.0/16`,
   no IPv6, 2 Availability Zones, 2 public and 2 private subnets, **NAT gateways: None**,
   **VPC endpoints: None**, DNS hostnames and DNS resolution both on, tag
   `Project = natyasutra-dev`. This creates `natyasutra-dev-vpc`, the four subnets, the route
   tables and an internet gateway.
2. **Security groups** (VPC, Security groups). AWS refuses names that start with `sg-`.
   - `natyasutra-dev-app`: inbound HTTP 80 and HTTPS 443 from `0.0.0.0/0`; outbound all.
     No SSH: shells go through Session Manager. Port 80 must stay open for Let's Encrypt.
   - `natyasutra-dev-db`: inbound MYSQL/Aurora 3306 with the source set to the security group
     `natyasutra-dev-app` (pick it from the list; do not type a CIDR); outbound all.

## 2. Database (RDS)

RDS, Databases, Create database, **Full configuration** (not Express or Easy create, which hide
the network settings):

| Setting | Value |
|---|---|
| Engine | MySQL, newest **8.4.x** (8.0 is out of standard support), Extended Support off |
| Template | Dev/Test (or Free tier: same thing here) |
| Deployment | Single-AZ, 1 instance (production: consider Multi-AZ) |
| Identifier | `natyasutra-dev-db` |
| Master user | `admin`, self managed, auto-generated password |
| Class and storage | Burstable `db.t4g.micro`, gp3 20 GiB |
| VPC | `natyasutra-dev-vpc`, DB subnet group: create new |
| Public access | **No** |
| Security group | `natyasutra-dev-db` only (remove `default`) |
| Certificate authority | default (`rds-ca-rsa2048-g1`) |
| Monitoring | Database Insights Standard, Enhanced Monitoring off, export the error log |
| **Initial database name** | **Empty.** Step 4 creates the database with the right collation |
| Backups | Dev: 1 to 7 days. Production: 14 days |
| Encryption | On, default `aws/rds` key |
| Deletion protection | On |

When the creation banner appears, open **View connection details** and save the master
password in a password manager. RDS shows it only once (Modify can set a new one). The
endpoint is on the database's Connectivity & security tab.

## 3. The EC2 instance

1. **Instance role** (IAM, Roles, Create role): AWS service, EC2, policy
   `AmazonSSMManagedInstanceCore`, name `natyasutra-dev-ec2`. This gives shells through
   Session Manager and lets the deploy workflow run commands.
2. **Launch** (EC2, Launch instances):

   | Setting | Value |
   |---|---|
   | Name and tags | `natyasutra-dev-admin`, plus `Project = natyasutra-dev` on the instance and volume |
   | AMI | **Ubuntu Server 24.04 LTS**, 64-bit x86 (CI tests Python 3.12 and nginx 1.24, as shipped by 24.04; do not use 26.04 without updating CI). Changing the AMI resets the network and storage fields, so choose it first |
   | Type | `t3.micro` for dev (with the swap file below); `t3.small` for production |
   | Key pair | Proceed without a key pair |
   | Network | `natyasutra-dev-vpc`, subnet `natyasutra-dev-subnet-public1-…`, auto-assign public IP **on**, existing security group `natyasutra-dev-app` |
   | Storage | 20 GiB gp3, **encrypted** with `aws/ebs` (Advanced, under Configure storage) |
   | IAM instance profile | `natyasutra-dev-ec2` |
   | Metadata | IMDSv2 only |

3. **Elastic IP** (EC2, Elastic IPs, Allocate; tag it; then Actions, Associate with the
   instance), so the DNS record survives restarts.
4. **DNS**: an `A` record for the admin host pointing to the Elastic IP. For
   `natyasutraonline.com` this is in HostGator's DNS manager (A Records, not TXT). Change no
   other record.

### Shell access

EC2, Instances, select the instance, **Connect**, **Session Manager**, Connect. The shell
starts as `ssm-user` in `sh`: type `bash` first.

**Paste one line at a time.** The Session Manager browser terminal runs only the first line of
a multi-line paste and glues the rest together. Every command below is a single line for that
reason.

### Base setup

```bash
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile && echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
sudo apt update
sudo apt install -y python3-venv python3.12-venv python3-pip nginx certbot git curl mysql-client
sudo useradd --system --create-home --shell /usr/sbin/nologin natya
sudo git clone -b v1 https://github.com/sivuu96/Natyasutra.git /opt/natyasutra && sudo chown -R natya:natya /opt/natyasutra
sudo -u natya python3 -m venv /opt/natyasutra/src/admin/.venv && sudo -u natya /opt/natyasutra/src/admin/.venv/bin/pip install -r /opt/natyasutra/src/admin/requirements.txt
sudo curl -o /etc/ssl/certs/rds-global-bundle.pem https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem
```

- The swap file is for `t3.micro` (1 GiB of RAM). It is not needed on `t3.small`.
- Clone `main` instead of `v1` for production.
- If `python3 -m venv` says "ensurepip is not available", the `apt install` did not finish:
  run it again, `sudo rm -rf /opt/natyasutra/src/admin/.venv`, and create the venv again.
- `http://<elastic-ip>` should now show "Welcome to nginx!". "Connection refused" means nginx
  is not installed yet; a timeout means the security group or the route is wrong.
- If the repository is ever private: `sudo -u natya ssh-keygen -t ed25519`, add
  `/home/natya/.ssh/id_ed25519.pub` as a read-only deploy key in GitHub, and clone
  `git@github.com:sivuu96/Natyasutra.git` instead.

## 4. Database users

Generate two passwords on the instance (hex needs no escaping in URLs or `sed`), and save them
as `natya_migrate` and `natya_app` in a password manager:

```bash
openssl rand -hex 24
```

Connect as the master user, then run each statement:

```bash
mysql --ssl-ca=/etc/ssl/certs/rds-global-bundle.pem -h <endpoint> -u admin -p
```

```sql
CREATE DATABASE natyasutra CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'natya_migrate'@'%' IDENTIFIED BY '<migrate-password>' REQUIRE SSL;
GRANT ALL ON natyasutra.* TO 'natya_migrate'@'%';
CREATE USER 'natya_app'@'%' IDENTIFIED BY '<app-password>' REQUIRE SSL;
GRANT SELECT, INSERT, UPDATE, DELETE ON natyasutra.* TO 'natya_app'@'%';
SELECT user FROM mysql.user WHERE user LIKE 'natya%';
```

Why two databases and two users:

| Name | What it is |
|---|---|
| `natyasutra` | The app's database: the tables from `db/ddl` |
| `natya_app` | Used by the running app. Rows only: if the app is compromised, the schema is out of reach |
| `natya_migrate` | Schema changes. Used by `deploy.sh` and step 5, never by the app |
| `admin` | The RDS master user. Used only to create the above |

## 5. Settings files and schema

Set the endpoint once per shell:

```bash
E=<endpoint>
```

**Migration settings** (`/etc/natyasutra-migrate.env`, read by `deploy.sh`):

```bash
sudo cp /opt/natyasutra/src/infra/ec2/migrate.env.example /etc/natyasutra-migrate.env
read -s -p "natya_migrate password: " P; echo
sudo sed -i "s/CHANGE_ME/$P/; s/your-db\.xxxxxxxx\.eu-west-1\.rds\.amazonaws\.com/$E/" /etc/natyasutra-migrate.env
sudo chown natya:natya /etc/natyasutra-migrate.env && sudo chmod 600 /etc/natyasutra-migrate.env && sudo grep -c "$E" /etc/natyasutra-migrate.env
```

The last line prints `1`. Then the schema and the staff admins:

```bash
sudo -u natya bash -c 'set -a; . /etc/natyasutra-migrate.env; set +a; cd /opt/natyasutra/src; DATABASE_URL="$MIGRATE_DATABASE_URL" admin/.venv/bin/python db/migrate.py'
sudo -u natya bash -c 'set -a; . /etc/natyasutra-migrate.env; set +a; cd /opt/natyasutra/src; DATABASE_URL="$MIGRATE_DATABASE_URL" admin/.venv/bin/python db/seed_admins.py'
```

- On an empty database `db/migrate.py` applies the baseline (`000_*.sql`) and any later files.
  It records applied files in `schema_migrations`; re-running skips them. MySQL commits each
  `CREATE TABLE` at once, so if a file fails halfway, drop the tables it created before running it
  again. On a database built from the older files (dev) it records the baseline as applied without
  running it.
- `db/seed_admins.py` gives the staff in `SEED_ADMINS` their accounts and roles. It adds missing
  accounts and roles and never takes a role away; to remove one, use `/admins`. Edit `SEED_ADMINS`
  and run it again to change a role when nobody can sign in as a superadmin.
- The old site's data is in dev already: it was loaded once, in December 2026, by scripts that are
  now in git under the tag `before-squash`. The dev database is the one that goes live.

**App settings** (`/etc/natyasutra-admin.env`, the only file the app loads). This fills in the
database URL and a new `SECRET_KEY`; the Brevo lines are filled in at step 7:

```bash
sudo cp /opt/natyasutra/src/infra/ec2/admin.env.example /etc/natyasutra-admin.env
read -s -p "natya_app password: " P; echo
S=$(openssl rand -hex 32); sudo sed -i "s/natya_app:CHANGE_ME/natya_app:$P/; s/your-db\.xxxxxxxx\.eu-west-1\.rds\.amazonaws\.com/$E/; s/^SECRET_KEY=CHANGE_ME/SECRET_KEY=$S/" /etc/natyasutra-admin.env; unset S P
sudo chown natya:natya /etc/natyasutra-admin.env && sudo chmod 600 /etc/natyasutra-admin.env && sudo grep CHANGE_ME /etc/natyasutra-admin.env
```

The last line lists only `SMTP_USER` and `SMTP_PASSWORD`.

- `SECRET_KEY` signs the session cookies and keys the PIN hashes. Do not reuse it. Changing it
  signs everyone out and invalidates pending codes.
- Keep the double quotes around values with spaces or `<` `>` (such as `SMTP_FROM`). Both
  systemd and bash read these files.
- With passwords other than hex, URL-encode special characters (`@` becomes `%40`).
- With `APP_ENV=production` the app refuses to start without a 32-character `SECRET_KEY` and
  an `SMTP_HOST`.

## 6. TLS certificate, nginx and the service

The DNS record must resolve first (check with `nslookup <host> 1.1.1.1`). Get the certificate
before enabling the admin site: nginx refuses a config whose certificate files do not exist.
Ubuntu's default site serves `/var/www/html` on port 80, which answers the challenge. Use a
real address for `-m` (expiry notices); certbot rejects `example.com` addresses.

```bash
H=admin-dev.natyasutraonline.com
sudo certbot certonly --webroot -w /var/www/html -d "$H" --agree-tos --no-eff-email -m <your-email> --deploy-hook "systemctl reload nginx"
sudo cp /opt/natyasutra/src/infra/ec2/nginx-admin.conf /etc/nginx/sites-available/natyasutra-admin
sudo sed -i "s/admin.example.org/$H/g" /etc/nginx/sites-available/natyasutra-admin
sudo ln -s /etc/nginx/sites-available/natyasutra-admin /etc/nginx/sites-enabled/ && sudo rm /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
sudo cp /opt/natyasutra/src/infra/ec2/natyasutra-admin.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now natyasutra-admin
echo 'natya ALL=(root) NOPASSWD: /usr/bin/systemctl restart natyasutra-admin, /usr/bin/systemctl --no-pager status natyasutra-admin' | sudo tee /etc/sudoers.d/natya && sudo chmod 440 /etc/sudoers.d/natya && sudo visudo -c
sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh origin/v1
```

The last command ends with "The admin app is up." Certbot installs a systemd timer that renews
the certificate through the same webroot (the admin site still serves
`/.well-known/acme-challenge/` on port 80) and reloads nginx. Check with
`sudo certbot renew --dry-run`.

## 7. Email (Brevo) and first sign-in

The app sends by **SMTP**, not with a Brevo API key.

1. Brevo, **SMTP & API**, **SMTP** tab: note the SMTP login (`…@smtp-brevo.com`) and generate an
   SMTP key named after the environment (`natyasutra-admin-dev`). Brevo shows the key once.
2. The sender in `SMTP_FROM` must be a verified sender in Brevo (Senders, Domains & Dedicated
   IPs). For production, first authenticate the domain there (Domains, Add a domain,
   authenticate manually) and add the records it lists in HostGator: a `brevo-code` TXT
   record, two DKIM CNAME records (`brevo1._domainkey`, `brevo2._domainkey`) and a `_dmarc` TXT
   record. The domain has no SPF or DMARC record yet, so nothing clashes. Then send from
   `no-reply@natyasutraonline.com`.
3. On the instance:

   ```bash
   read -p "Brevo SMTP login: " U
   read -s -p "Brevo SMTP key: " K; echo
   sudo sed -i "s/^SMTP_USER=.*/SMTP_USER=$U/; s/^SMTP_PASSWORD=.*/SMTP_PASSWORD=$K/; s/^SMTP_FROM=.*/SMTP_FROM=\"NatyaSutra <sender@your-domain>\"/" /etc/natyasutra-admin.env; unset U K
   sudo grep -c CHANGE_ME /etc/natyasutra-admin.env; sudo systemctl restart natyasutra-admin; systemctl is-active natyasutra-admin
   ```

   This prints `0` and `active`.
4. Sign in at `https://<host>/login` with a superadmin's address (from `db/seed_admins.py`). The
   code arrives by email and is valid for 10 minutes. Then open **Who can sign in** to add
   others, and keep at least two superadmins. If no email arrives:
   `sudo journalctl -u natyasutra-admin -n 30 --no-pager`.

## 8. Picture storage (S3)

Pictures uploaded in the admin go from the browser straight to a private S3 bucket
(`admin/app/uploads.py`). The admin server signs each upload with the instance's role, so no
AWS key is stored anywhere. Without `MEDIA_BUCKET`, uploads are off in production and the
picture fields take links only.

1. **S3, Create bucket**: name `natyasutra-dev-media` (names are global: add a suffix if it is
   taken), region `ap-southeast-1`, **Block all public access** on, encryption SSE-S3, tag
   `Project = natyasutra-dev`.
2. The bucket's **Permissions, Cross-origin resource sharing (CORS)**, so the admin page may
   send files to it:

   ```json
   [
     { "AllowedOrigins": ["https://admin-dev.natyasutraonline.com"],
       "AllowedMethods": ["POST"], "AllowedHeaders": ["*"], "MaxAgeSeconds": 3000 }
   ]
   ```

3. **IAM, Roles, `natyasutra-dev-ec2`**, Add permissions, Create inline policy, JSON, named
   `media-bucket`:

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       { "Effect": "Allow", "Action": ["s3:PutObject", "s3:GetObject"],
         "Resource": "arn:aws:s3:::BUCKET_NAME/*" },
       { "Effect": "Allow", "Action": "s3:ListBucket", "Resource": "arn:aws:s3:::BUCKET_NAME" }
     ]
   }
   ```

   `s3:ListBucket` lets the app tell a missing file from a forbidden one.
4. On the instance, set the bucket's name and restart:

   ```bash
   read -p "Bucket name: " B; echo "MEDIA_BUCKET=$B" | sudo tee -a /etc/natyasutra-admin.env >/dev/null; unset B
   sudo systemctl restart natyasutra-admin; systemctl is-active natyasutra-admin
   ```

   Then the Images tab of a class shows **Upload from this computer**.

**The old site's pictures** sit in the bucket under `legacy/…`, each with its web sizes. They were
copied once from the old site's `uploads` folder by a script that is now in git under the tag
`before-squash`.

## 9. The public website and the site API

The website (`src/web`, Next.js) and the site API (`src/api`) run on the same instance as the admin, from the
same clone, and are deployed by the same `deploy.sh` on every push. Dev's website is
`dev.natyasutraonline.com`.

| Piece | Where | Notes |
|---|---|---|
| Site API (FastAPI) | `127.0.0.1:8100` | `natyasutra-site-api`, in the admin's venv, as `natya_readonly`. Not published: only the website and the admin's preview call it |
| Website (Next.js, Node 22) | `127.0.0.1:3000` | `natyasutra-web`. `deploy.sh` builds it (`npm ci` when the lock file changes, then `next build`) |
| nginx | the website's host name | `nginx-site.conf`. On dev, plus `nginx-site-noindex.conf`: every page says `noindex` and `robots.txt` blocks crawlers |
| Pictures | CloudFront in front of the media bucket | It can read only `uploads/`, `legacy/` and `site/`. The bucket stays private |

`deploy.sh` stops the website while it builds (a t3.micro needs the memory), so the site is down for a few
minutes on each deploy, and the deploy's limit is 25 minutes. Production should build elsewhere or on a larger
instance.

Every command below is one line, from a Session Manager shell (`bash` first).

### 9.1 DNS

In HostGator's DNS manager, an `A` record `dev` pointing to the **same Elastic IP** as `admin-dev`. Change no
other record.

### 9.2 The picture address (CloudFront)

1. **CloudFront, Create distribution.**
   - Origin: the media bucket, chosen from the list (the `….s3.ap-southeast-1.amazonaws.com` address, not a
     website endpoint).
   - Origin access: **Origin access control settings**, create a new control that signs requests.
   - Viewer protocol policy: **Redirect HTTP to HTTPS**. Allowed methods: **GET, HEAD**.
   - Cache policy: **CachingOptimized**.
   - Web Application Firewall: **do not enable** (it is charged by the month).
   - Price class: **North America, Europe, Asia, Middle East and Africa** (it includes India).
   - Default root object: empty. Tag `Project = natyasutra-dev`.
2. **Do not use CloudFront's "Copy policy"**: it lets CloudFront read the whole bucket, including `transfer/`.
   Instead, on the bucket, **Permissions, Bucket policy**, add this statement (keep any statement already
   there), with the bucket name, the account number and the distribution's ID:

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Sid": "WebsitePicturesOnly",
       "Effect": "Allow",
       "Principal": { "Service": "cloudfront.amazonaws.com" },
       "Action": "s3:GetObject",
       "Resource": ["arn:aws:s3:::BUCKET_NAME/uploads/*", "arn:aws:s3:::BUCKET_NAME/legacy/*",
                    "arn:aws:s3:::BUCKET_NAME/site/*"],
       "Condition": { "StringEquals": {
         "AWS:SourceArn": "arn:aws:cloudfront::ACCOUNT_ID:distribution/DISTRIBUTION_ID" } }
     }]
   }
   ```

   "Block all public access" stays on: CloudFront reads as a service, not as the public.
3. When the distribution is deployed, note its address (`https://d….cloudfront.net`). A picture under
   `legacy/` or `uploads/` opens at that address plus its key; anything under `transfer/` gives
   `AccessDenied`.
4. Optional: upload a hero picture to the bucket as `site/defaults/hero.webp`. Every hero without its own
   picture falls back to it. (It can also be replaced per page in Site > Page layouts.)

### 9.3 The read-only database user

The site API only reads. If `natya_readonly` was not made already (see "Looking at the database"), make it in a
`mysql` session as `admin`, with a new `openssl rand -hex 24` password saved in the password manager:

```sql
CREATE USER 'natya_readonly'@'%' IDENTIFIED BY '<readonly-password>' REQUIRE SSL;
GRANT SELECT ON natyasutra.* TO 'natya_readonly'@'%';
```

### 9.4 Node.js 22

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt install -y nodejs
node --version
```

The last line prints `v22.…`. CI builds the website on Node 22 too.

### 9.5 Settings files

In one shell, so the preview secret reaches both files (`E` is the database endpoint, as in step 5):

```bash
E=<endpoint>
sudo cp /opt/natyasutra/src/infra/ec2/site-api.env.example /etc/natyasutra-site-api.env
read -s -p "natya_readonly password: " P; echo
read -p "CloudFront address (https://d....cloudfront.net): " M
PS=$(openssl rand -hex 32); sudo sed -i "s/natya_readonly:CHANGE_ME/natya_readonly:$P/; s/your-db\.xxxxxxxx\.eu-west-1\.rds\.amazonaws\.com/$E/; s#^SITE_API_MEDIA_BASE_URL=.*#SITE_API_MEDIA_BASE_URL=${M%/}#; s/^SITE_API_PREVIEW_SECRET=.*/SITE_API_PREVIEW_SECRET=$PS/" /etc/natyasutra-site-api.env
printf 'SITE_API_URL=http://127.0.0.1:8100\nSITE_URL=https://dev.natyasutraonline.com\nPREVIEW_SECRET=%s\n' "$PS" | sudo tee -a /etc/natyasutra-admin.env >/dev/null; unset P M PS
sudo chown natya:natya /etc/natyasutra-site-api.env && sudo chmod 600 /etc/natyasutra-site-api.env && sudo grep -c CHANGE_ME /etc/natyasutra-site-api.env
sudo cp /opt/natyasutra/src/infra/ec2/web.env.example /etc/natyasutra-web.env && sudo sed -i "s#https://site.example.org#https://dev.natyasutraonline.com#" /etc/natyasutra-web.env && sudo chown natya:natya /etc/natyasutra-web.env && sudo chmod 600 /etc/natyasutra-web.env
```

The `grep -c` line prints `0`. Run the `printf` line once only: it adds to the admin's file.

- `PREVIEW_SECRET` (admin) and `SITE_API_PREVIEW_SECRET` (site API) must be equal: they sign and check the
  admin's draft-preview links.
- `SITE_API_INTENT=mock` gives the six made-up visitor states (`/visitor?state=…`). For a test site only.

### 9.6 Certificate and nginx

The admin's port-80 site answers the certificate challenge for the new name too (it is nginx's default site).

```bash
H=dev.natyasutraonline.com
nslookup "$H" 1.1.1.1
sudo certbot certonly --webroot -w /var/www/html -d "$H" --agree-tos --no-eff-email -m <your-email> --deploy-hook "systemctl reload nginx"
sudo cp /opt/natyasutra/src/infra/ec2/nginx-site.conf /etc/nginx/sites-available/natyasutra-site && sudo sed -i "s/site.example.org/$H/g" /etc/nginx/sites-available/natyasutra-site
sudo cp /opt/natyasutra/src/infra/ec2/nginx-site-noindex.conf /etc/nginx/snippets/natyasutra-noindex.conf
sudo ln -s /etc/nginx/sites-available/natyasutra-site /etc/nginx/sites-enabled/ && sudo nginx -t && sudo systemctl reload nginx
```

The noindex snippet is for dev only; never install it on the live site.

Then the catch-all (`nginx-catchall.conf`): a request by the bare IP or any other name gets no answer, instead of
the admin's sign-in page. Install it after the certificates: until then the admin's port-80 site is the fallback
that answers certbot for a new name.

```bash
sudo cp /opt/natyasutra/src/infra/ec2/nginx-catchall.conf /etc/nginx/sites-available/natyasutra-catchall && sudo ln -s /etc/nginx/sites-available/natyasutra-catchall /etc/nginx/sites-enabled/ && sudo nginx -t && sudo systemctl reload nginx
```

### 9.7 Services, permissions and the first deploy

```bash
sudo cp /opt/natyasutra/src/infra/ec2/natyasutra-site-api.service /opt/natyasutra/src/infra/ec2/natyasutra-web.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable natyasutra-site-api natyasutra-web
echo 'natya ALL=(root) NOPASSWD: /usr/bin/systemctl restart natyasutra-admin, /usr/bin/systemctl --no-pager status natyasutra-admin, /usr/bin/systemctl restart natyasutra-site-api, /usr/bin/systemctl --no-pager status natyasutra-site-api, /usr/bin/systemctl stop natyasutra-web, /usr/bin/systemctl start natyasutra-web, /usr/bin/systemctl --no-pager status natyasutra-web' | sudo tee /etc/sudoers.d/natya && sudo chmod 440 /etc/sudoers.d/natya && sudo visudo -c
sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh origin/v1
```

The services are enabled, not started: the first deploy builds the website, then starts both. It takes several
minutes the first time (`npm ci`), and ends with "The website is up."

### 9.8 Deploys and checks

- In GitHub, environment `admin-dev`, add the variable `SITE_PUBLIC_URL` = `https://dev.natyasutraonline.com`
  (no trailing slash). Each deploy then also checks the website's home page.
- `https://dev.natyasutraonline.com` opens the home page. `curl -sI https://dev.natyasutraonline.com | grep -i robots`
  prints `x-robots-tag: noindex, nofollow`, and `/robots.txt` says `Disallow: /`.
- In the admin, Site > Page layouts, a layout's preview shows the page, and "Open the preview on the site" opens it
  on the website with the Preview bar.
- Logs: `sudo journalctl -u natyasutra-web -n 50 --no-pager`, `sudo journalctl -u natyasutra-site-api -n 50 --no-pager`.

## Looking at the database

RDS MySQL has no table browser in the AWS console (the RDS Query Editor works only with
Aurora), and the database has no public address. Every way in goes through the EC2 instance.

**Quick look, from a Session Manager shell:**

```bash
mysql --ssl-ca=/etc/ssl/certs/rds-global-bundle.pem -h <endpoint> -u admin -p natyasutra
```

`admin` can change anything, so keep to `SELECT`. Useful queries:

```sql
SELECT a.id, a.email, r.role, a.status, a.last_login_at FROM usr_accounts a JOIN usr_account_roles r ON r.account_id = a.id WHERE r.role IN ('admin','superadmin') AND r.revoked_at IS NULL;
SELECT created_at, identifier_tried, outcome FROM log_login_attempts ORDER BY id DESC LIMIT 20;
SELECT kind, status, COUNT(*) FROM cnt_item GROUP BY kind, status;
SELECT created_at, item_id, action, changed_fields FROM log_content_changes ORDER BY id DESC LIMIT 20;
```

**A desktop tool (DBeaver, MySQL Workbench), through a Session Manager tunnel.** Systems
Manager forwards a port on your computer, through the instance, to RDS. No SSH, no open port
and no security group change.

One-time setup:

1. On your computer, install the AWS CLI v2 and the Session Manager plugin (both from AWS's
   download pages).
2. Give the CLI credentials: IAM, Users, your user, Security credentials, Create access key
   (Command Line Interface), then `aws configure` with region `ap-southeast-1`. Your IAM user
   needs `ssm:StartSession` on the instance and on the document
   `AWS-StartPortForwardingSessionToRemoteHost`. Keep the access key in your password manager,
   and delete it when you no longer need it.
3. Create a read-only database user for browsing, so a wrong click can't change data. In the
   `mysql` session above, with a new `openssl rand -hex 24` password:

   ```sql
   CREATE USER 'natya_readonly'@'%' IDENTIFIED BY '<readonly-password>' REQUIRE SSL;
   GRANT SELECT ON natyasutra.* TO 'natya_readonly'@'%';
   ```

Each time:

1. Open the tunnel in a terminal (PowerShell on Windows) and leave it open:

   ```
   aws ssm start-session --region ap-southeast-1 --target <instance-id> --document-name AWS-StartPortForwardingSessionToRemoteHost --parameters "host=<endpoint>,portNumber=3306,localPortNumber=3307"
   ```

   It prints "Waiting for connections…" when ready.
2. In the tool, a MySQL connection to host `localhost`, port `3307`, database `natyasutra`,
   user `natya_readonly`. Set the driver properties `useSSL=true` and
   `verifyServerCertificate=false`: the connection is still encrypted, but the certificate
   names the RDS endpoint, not `localhost`, so the name check has to be off.

Closing the terminal closes the tunnel. Session Manager records who opened each session.

## Deploying new versions

**Automatically.** `.github/workflows/deploy.yml` runs on every push to `v1` (environment
`admin-dev`) and `main` (environment `admin-production`), and by hand from the Actions tab
(Run workflow, from `v1` or `main`). It:

1. Runs all of CI (`ci.yml`). A failing check stops the deploy.
2. Signs in to AWS with GitHub's OIDC token as the environment's deploy role. No AWS keys are
   stored in GitHub.
3. Sends `sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh <commit>` to the instance with
   Systems Manager Run Command (`AWS-RunShellScript`, 10-minute limit), waits for it, and prints
   its output.
4. Fetches `<ADMIN_PUBLIC_URL>/login` and fails unless it answers over HTTPS with HSTS.

On the instance, `deploy.sh`:

1. `git fetch`, then checks out the exact commit (detached).
2. `pip install -r src/admin/requirements.txt` into the venv.
3. Applies new files in `src/db/ddl` as `natya_migrate` (from `/etc/natyasutra-migrate.env`).
4. Restarts `natyasutra-admin` (allowed by `/etc/sudoers.d/natya`).
5. Fails unless `http://127.0.0.1:8000/login` answers within 30 seconds.
6. Once step 9 is done (the services are installed): restarts the site API and checks `/api/health`; then runs
   `npm ci` if `package-lock.json` changed, stops the website, builds it, starts it and checks its home page.

### Setting up an environment's deploy (once)

1. **GitHub**: Settings, Environments, `admin-dev` (or `admin-production`). Deployment
   branches: Selected branches, only `v1` (or only `main`). For production, also add a
   required reviewer.
2. **AWS, OIDC provider** (once per account): IAM, Identity providers, Add provider, OpenID
   Connect, URL `https://token.actions.githubusercontent.com`, audience `sts.amazonaws.com`.
3. **AWS, deploy role** `natyasutra-dev-github-deploy`: IAM, Roles, Create role, Custom trust
   policy:

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [{
       "Effect": "Allow",
       "Principal": { "Federated": "arn:aws:iam::ACCOUNT_ID:oidc-provider/token.actions.githubusercontent.com" },
       "Action": "sts:AssumeRoleWithWebIdentity",
       "Condition": {
         "StringEquals": {
           "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
           "token.actions.githubusercontent.com:sub": "repo:sivuu96@86975630/Natyasutra@1452899338:environment:admin-dev"
         }
       }
     }]
   }
   ```

   - The `sub` value names the environment, not the branch. This repository uses GitHub's
     immutable subject format, which adds the owner's and the repository's numeric IDs, so a
     deleted and re-created repository with the same name cannot use the role. To see the
     prefix: `gh api repos/sivuu96/Natyasutra/actions/oidc/customization/sub`
     (`sub_claim_prefix`). With the old format (`repo:sivuu96/Natyasutra:environment:admin-dev`)
     AWS refuses with "Not authorized to perform sts:AssumeRoleWithWebIdentity".
   - The IAM editor warns that the value names no branch. That is expected: the environment's
     deployment branch rule already allows only one branch.
   - Use `environment:admin-production` for the production role.

   Then add an inline policy `deploy-admin-dev` (Add permissions, Create inline policy, JSON):

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       { "Effect": "Allow", "Action": "ssm:SendCommand",
         "Resource": [
           "arn:aws:ssm:ap-southeast-1::document/AWS-RunShellScript",
           "arn:aws:ec2:ap-southeast-1:ACCOUNT_ID:instance/INSTANCE_ID"
         ] },
       { "Effect": "Allow", "Action": "ssm:GetCommandInvocation", "Resource": "*" }
     ]
   }
   ```

4. **GitHub environment settings**:

   | Name | Kind | Value |
   |---|---|---|
   | `AWS_DEPLOY_ROLE_ARN` | secret | The role's ARN |
   | `AWS_REGION` | variable | `ap-southeast-1` |
   | `EC2_INSTANCE_ID` | variable | The instance ID (`i-…`) |
   | `ADMIN_PUBLIC_URL` | variable | `https://admin-dev.natyasutraonline.com`, no trailing slash |
   | `SITE_PUBLIC_URL` | variable, optional | `https://dev.natyasutraonline.com` once step 9 is done; each deploy then checks the website too |

   If one is missing, the deploy stops at its first step and names it.

**By hand**, from a Session Manager shell:

```bash
sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh origin/v1     # dev: latest v1
sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh origin/main   # production: latest main
sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh <commit>      # a specific commit
```

To roll back, deploy the previous commit. Schema files are not undone: write a new one that
reverses the change.

## The dev environment as built

Built on 2026-12-03 in `ap-southeast-1`, all tagged `Project = natyasutra-dev`. IDs, the
endpoint and the account number are in the AWS console and in the `admin-dev` GitHub
environment, not here.

| AWS resource | Name | Notes |
|---|---|---|
| VPC | `natyasutra-dev-vpc` | `10.0.0.0/16`, 2 public and 2 private subnets in `1a` and `1b`, internet gateway, no NAT |
| Security groups | `natyasutra-dev-app`, `natyasutra-dev-db` | As in step 1 |
| RDS | `natyasutra-dev-db` | MySQL 8.4.11, `db.t4g.micro`, 20 GiB gp3, single-AZ, encrypted, not public |
| EC2 | `natyasutra-dev-admin` | Ubuntu 24.04, `t3.micro`, 20 GiB gp3 encrypted, public subnet `1a`, IMDSv2 |
| Elastic IP | (tagged) | Associated with the instance; `admin-dev.natyasutraonline.com` points to it |
| IAM role | `natyasutra-dev-ec2` | Instance profile, `AmazonSSMManagedInstanceCore` |
| IAM role | `natyasutra-dev-github-deploy` | OIDC trust for `admin-dev`, inline policy `deploy-admin-dev` |
| IAM OIDC provider | `token.actions.githubusercontent.com` | Shared by all environments in the account |

Outside AWS: the `A` record `admin-dev` in HostGator DNS; a Let's Encrypt certificate for the
host (renews automatically); Brevo SMTP key `natyasutra-admin-dev`. **Dev currently sends from
the team's verified Gmail sender**, which is fine for testing. Switch to an address on the
authenticated domain (step 7) before production.

### What is on the instance

| Path or unit | What it is | Owner, mode |
|---|---|---|
| `/opt/natyasutra` | Git clone, checked out at the deployed commit (detached) | `natya` |
| `/opt/natyasutra/src/admin/.venv` | Python 3.12 venv with `requirements.txt` | `natya` |
| `/etc/natyasutra-admin.env` | App settings: `natya_app` URL, `SECRET_KEY`, Brevo SMTP, sender | `natya`, `600` |
| `/etc/natyasutra-migrate.env` | `natya_migrate` URL | `natya`, `600` |
| `/etc/ssl/certs/rds-global-bundle.pem` | RDS CA bundle, used for TLS to the database | `root` |
| `/etc/systemd/system/natyasutra-admin.service` | The app: uvicorn on `127.0.0.1:8000` as `natya`, read-only filesystem, restarts on failure | `root` |
| `/etc/nginx/sites-enabled/natyasutra-admin` | Link to `sites-available/natyasutra-admin`: HTTP→HTTPS, TLS, security headers, `/login` limited to 10 a minute per address (burst 5, then 429), `/static` served directly | `root` |
| `/etc/nginx/sites-enabled/natyasutra-catchall` | Link to `sites-available/natyasutra-catchall`: any other host name, or the bare IP, gets no answer | `root` |
| `/etc/letsencrypt/live/<host>/` | Certificate and key; `certbot.timer` renews them | `root` |
| `/etc/sudoers.d/natya` | Lets `natya` restart the service and read its status, nothing else | `root`, `440` |
| `/swapfile` | 2 GiB swap, in `/etc/fstab` | `root`, `600` |
| `/home/natya/migration-report*.json` | The old-site loads' reports, kept from December 2026 | `natya` |
| `natya` | System user, no login shell, runs the app and deployments | |
| `ssm-user` | Created by Session Manager for interactive shells; has sudo | |

Useful commands:

```bash
systemctl status natyasutra-admin --no-pager
sudo journalctl -u natyasutra-admin -n 50 --no-pager
sudo tail -n 50 /var/log/nginx/access.log
git -C /opt/natyasutra log -1 --oneline
sudo certbot certificates
```

### Still to do on dev

- Set up picture storage (step 8) and copy the old site's pictures into it.
- Authenticate `natyasutraonline.com` in Brevo and switch the sender (step 7).

## Plan: Cloudflare Tunnel and Access (for production)

**Status: planned, not built or tested.** Try it on dev first, then build production this way.

### What changes

Today anyone on the internet can reach the sign-in page, and the instance accepts HTTPS from
everywhere. With this plan:

```
Today:   browser ──HTTPS──► EC2 :443 (nginx) ──► app
Planned: browser ──HTTPS──► Cloudflare Access ──► Cloudflare Tunnel ◄──outbound── cloudflared (EC2)
                            "who are you?"                                          │
                            only allow-listed emails                                 ▼
                                                                    nginx 127.0.0.1:8080 ──► app
```

- **Cloudflare Access** asks every visitor for their email address and emails them a one-time
  code. Only addresses on the allow list get through, typically for 24 hours. Everyone else is
  stopped at Cloudflare and never reaches the instance. This ends code guessing and code-email
  flooding, and hides the admin from the internet. Admins then sign in to the app as today, so
  they sign in twice.
- **Cloudflare Tunnel**: `cloudflared` on the instance opens an **outbound** connection to
  Cloudflare, which carries the traffic. So:
  - the security group needs **no inbound rules at all** (no 80, no 443, still no SSH);
  - HTTPS ends at Cloudflare with its own certificate, so **certbot is no longer needed**;
  - the server's address no longer matters to visitors: nobody can bypass Cloudflare by using
    the IP directly.
- The free Zero Trust plan covers up to 50 users.

What stays: nginx (rate limit, security headers, static files), the app, RDS, Brevo, Session
Manager, and the deploy through Systems Manager. The instance still needs a public IP (or a NAT
gateway) for its **outbound** traffic: GitHub, PyPI, Ubuntu updates, Brevo, AWS and Cloudflare.

### Before you start: DNS must move to Cloudflare

Tunnel and Access both need the domain's DNS on Cloudflare. Today `natyasutraonline.com` is at
HostGator, and it also carries **the live public website** and **Google Workspace email** (MX
records). Moving it affects both, so:

- **Get Invis's agreement first.** They run the domain and the live site.
- If they say no, use a separate domain for the admin (for example a new
  `natyasutra-admin.com`), registered or moved to Cloudflare. Nothing of theirs changes.

Moving `natyasutraonline.com` (once agreed):

1. Cloudflare dashboard, **Add a domain**, `natyasutraonline.com`, **Free** plan. Cloudflare
   scans and imports the existing records.
2. **Compare the imported records with HostGator's zone, one by one** (HostGator, DNS
   Records). They must all be there: the `@` and `www` records of the live site, the five Google
   `MX` records, any `TXT` records (Google verification, and Brevo's once added), and the
   `admin-dev` A record. Add any that are missing.
3. Set **every imported record to DNS only (grey cloud)** for now, so the live site and email
   behave exactly as before. `MX` records are always DNS only.
4. At the registrar (HostGator, Domains, Nameservers), replace the `dns1`–`dns4.hostgator.in`
   nameservers with the two Cloudflare gives you.
5. Wait until Cloudflare shows the domain as **Active** (minutes to a day). Check the live site
   and send yourself an email at a domain address.

To undo, put the HostGator nameservers back.

### 1. Create the tunnel

1. Cloudflare dashboard, **Zero Trust**, **Networks**, **Tunnels**, **Create a tunnel**,
   **Cloudflared**, name it `natyasutra-dev-admin`.
2. Choose **Debian**, 64-bit. The page shows commands to add Cloudflare's package repository,
   install `cloudflared`, and run `sudo cloudflared service install <token>`. Run them in a
   Session Manager shell, one line at a time. The token is a secret: don't paste it anywhere
   else.
3. The tunnel shows as **Healthy** in the dashboard. On the instance:
   `systemctl status cloudflared --no-pager`. Like the app, it starts at boot.

### 2. Point nginx at the tunnel

Replace the HTTPS site with one that listens only on the loopback, for `cloudflared`. Create
`/etc/nginx/sites-available/natyasutra-admin-tunnel` (with `sudo nano`) containing:

```nginx
# Admin site behind Cloudflare Tunnel. Only cloudflared on this machine connects to it.
limit_req_zone $binary_remote_addr zone=natya_login:10m rate=10r/m;
limit_req_status 429;

server {
    listen 127.0.0.1:8080;
    server_name admin-dev.natyasutraonline.com;

    # The connection comes from cloudflared on 127.0.0.1. Cloudflare passes the visitor's
    # address in CF-Connecting-IP: use it, so the rate limit and the login log see visitors.
    set_real_ip_from 127.0.0.1;
    real_ip_header CF-Connecting-IP;

    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Content-Type-Options nosniff always;
    add_header X-Frame-Options DENY always;
    add_header Referrer-Policy same-origin always;

    client_max_body_size 1m;

    location /static/ {
        alias /opt/natyasutra/src/admin/app/static/;
        expires 7d;
    }

    location /login {
        limit_req zone=natya_login burst=5 nodelay;
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 60s;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 60s;
    }
}
```

`X-Forwarded-Proto` is fixed to `https` because visitors always use HTTPS to Cloudflare. Both
files define the `natya_login` zone, so they can't be enabled at the same time: switch in one
go (the site is down for a minute or two):

```bash
sudo ln -s /etc/nginx/sites-available/natyasutra-admin-tunnel /etc/nginx/sites-enabled/ && sudo rm /etc/nginx/sites-enabled/natyasutra-admin
sudo nginx -t && sudo systemctl reload nginx
```

Once this is proven on dev, add the file to the repository as `infra/ec2/nginx-admin-tunnel.conf`
and add it to the `nginx -t` check in `ci.yml`.

### 3. Route the host name through the tunnel

1. In the Cloudflare DNS for the domain, **delete** the `admin-dev` A record (the tunnel creates
   its own record, and the two can't coexist).
2. Zero Trust, Networks, Tunnels, `natyasutra-dev-admin`, **Public hostname**, **Add**:
   subdomain `admin-dev`, domain `natyasutraonline.com`, service type **HTTP**, URL
   `127.0.0.1:8080`.
3. Cloudflare creates a proxied (orange cloud) `CNAME` to the tunnel and serves HTTPS with its
   own certificate. `https://admin-dev.natyasutraonline.com/login` works again.

### 4. Put Access in front

1. Zero Trust, **Settings**, **Authentication**: make sure **One-time PIN** is a login method.
2. Zero Trust, **Access**, **Applications**, **Add an application**, **Self-hosted**:
   - Name `NatyaSutra admin (dev)`, domain `admin-dev.natyasutraonline.com`, session duration
     24 hours.
   - Policy `Admins`, action **Allow**, include **Emails** (the admins' addresses) or **Emails
     ending in** `@invis.in`. Keep it in step with the app's admin list.
3. Open the admin in a private browser window: Cloudflare's page asks for an email first. An
   address not on the list gets no code.

### 5. Let the deploy's smoke test through

The deploy workflow fetches `<ADMIN_PUBLIC_URL>/login` from GitHub's servers, which Access would
now stop.

1. Zero Trust, Access, **Service credentials**, **Service tokens**, **Create**:
   `github-deploy-dev`. Copy the Client ID and Client Secret (shown once).
2. In the Access application, add a second policy: action **Service Auth**, include **Service
   Token** `github-deploy-dev`.
3. In the GitHub environment `admin-dev`, add the secrets `CF_ACCESS_CLIENT_ID` and
   `CF_ACCESS_CLIENT_SECRET`.
4. Change the smoke test in `.github/workflows/deploy.yml` to send them:

   ```yaml
   - name: Smoke test the public sign-in page
     env:
       URL: ${{ vars.ADMIN_PUBLIC_URL }}
       CF_ID: ${{ secrets.CF_ACCESS_CLIENT_ID }}
       CF_SECRET: ${{ secrets.CF_ACCESS_CLIENT_SECRET }}
     run: |
       curl --fail --silent --show-error --output /dev/null --dump-header headers.txt \
         -H "CF-Access-Client-Id: $CF_ID" -H "CF-Access-Client-Secret: $CF_SECRET" "$URL/login"
       grep -qi '^strict-transport-security:' headers.txt
   ```

The deploy itself is unaffected: Systems Manager and `deploy.sh` never go through Cloudflare.

### 6. Close the instance to the internet

When everything above works:

1. EC2, Security groups, `natyasutra-dev-app`, **Edit inbound rules**: delete the HTTP and HTTPS
   rules. **Inbound is now empty.** Outbound stays open. `natyasutra-dev-db` still allows 3306
   from this group, which is unaffected.
2. Stop the certificate renewals, which can no longer reach the instance:
   `sudo systemctl disable --now certbot.timer`.
3. Check: `https://admin-dev.natyasutraonline.com` still works through Cloudflare, and
   `https://<elastic-ip>` now times out.

The Elastic IP is no longer used by visitors. Keep a public IP for outbound traffic anyway:
either keep the Elastic IP (simplest) or release it and rely on the automatic public IP, since
nothing points at the address any more.

### Undo

Re-add the HTTP and HTTPS inbound rules, re-enable `natyasutra-admin` and remove
`natyasutra-admin-tunnel` in `sites-enabled`, put the `admin-dev` A record back (pointing at
the Elastic IP), re-enable `certbot.timer` and run `sudo certbot renew`, then remove the tunnel's
public hostname. The app and the database are not touched by any of this.

### After the switch, update

- This guide's steps 1 and 6, "What runs where" and "The dev environment as built".
- `ARCHITECTURE.md`: the diagrams, the network and nginx sections, the security layers.
- `nginx-admin-tunnel.conf` into the repository and CI, as noted in point 2.

## Checks

All of these passed on dev on 2026-12-03:

- `curl -I https://<host>/login` returns 200 with `Strict-Transport-Security` set, and
  `http://` redirects to `https://`.
- Quick repeated requests to `/login` return 429 from about the seventh on.
- A real code reaches the inbox, and signing in works.
- The deploy workflow passes from `v1`: CI, Run Command, and the public sign-in check.

Also check:

- Signing in with a wrong code shows the same message as a code that expired.
- `journalctl -u natyasutra-admin` shows no tracebacks and no PINs or passwords. In production
  the PIN is never logged, only emailed.

## Backups and recovery

- RDS automated backups: 14 days in production. Test a restore once before go-live.
- The old-site load was done once, in December 2026; its scripts are in git under the tag `before-squash`.
- The instance holds no data: rebuilding it means steps 3 and 5 to 7 (the settings files need
  the passwords from the password manager), with the same database.

### Putting the database back after testing

To let people try anything on dev and then return the database to exactly how it was, take a
backup before the testing and restore it afterwards. In Session Manager, as root (`sudo -i`):

```bash
bash /opt/natyasutra/src/infra/ec2/db_backup.sh
```

It stops the app for a few seconds, writes `/var/backups/natyasutra/natyasutra-<when>.sql.gz` and
a `.fingerprint` (each table's row count and checksum), readable only by root: the backup holds
customers' personal data, so keep it on the instance. As a second copy, take a manual RDS snapshot
(RDS, Databases, the database, Actions, Take snapshot) and tag it `Project = natyasutra-dev`.

After the testing, see what changed (this changes nothing), then put the backup back:

```bash
bash /opt/natyasutra/src/infra/ec2/db_restore.sh
```

```bash
bash /opt/natyasutra/src/infra/ec2/db_restore.sh --apply
```

The restore stops the app, removes every table, loads the backup, applies any schema files deployed
since (so the code and the tables still match), compares every table with the fingerprint and starts
the app. It ends with "all N tables match the backup exactly", or names the tables a newer schema
file changed. Everything done during the testing is gone: orders, edits, sign-ups, admins added.
Pictures uploaded during the testing stay in S3 unused; the app never deletes or overwrites a picture,
so the ones the backup uses are all still there. Don't deploy while a restore runs. Delete the backup
files when they are no longer needed.
