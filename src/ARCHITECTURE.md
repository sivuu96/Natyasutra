# NatyaSutra admin: architecture

How the admin app is built, where it runs, what happens on each request, and how a change gets
from a commit to the live server. It describes the code and the dev environment as they are
(December 2026), not the target design. For the steps to build an environment, see
[infra/ec2/README.md](infra/ec2/README.md).

## Contents

- [In plain words](#in-plain-words): where the app lives and how it knows which page to show

1. [The system at a glance](#1-the-system-at-a-glance)
2. [The network](#2-the-network)
3. [Inside the EC2 instance](#3-inside-the-ec2-instance)
4. [What happens on a request](#4-what-happens-on-a-request)
5. [Sign-in](#5-sign-in)
6. [Roles and what each page allows](#6-roles-and-what-each-page-allows)
7. [The database](#7-the-database)
8. [Deploying a change](#8-deploying-a-change)
9. [Security, layer by layer](#9-security-layer-by-layer)
10. [Failure and recovery](#10-failure-and-recovery)
11. [Limits of the current design](#11-limits-of-the-current-design)
12. [Where things live in the repository](#12-where-things-live-in-the-repository)

## In plain words

Start here if you are new. The numbered sections below go into the details.

### The code lives on the EC2 instance, the data lives on RDS

The database is **not** on the EC2 instance. RDS is a separate server that AWS runs, in the
private part of the network. The instance connects to it over the network (port 3306,
encrypted):

```
┌──────────────── EC2 instance ────────────────┐        ┌──── RDS (separate server) ────┐
│  nginx  →  admin app (Python)                 │ ─────► │  MySQL: all the data          │
│  code in /opt/natyasutra                      │  3306  │  (accounts, content, logs)    │
└───────────────────────────────────────────────┘        └───────────────────────────────┘
```

So the instance holds no data of its own. If it were deleted and rebuilt, nothing in the
database would be lost.

### The instance has a full clone of the repository

At setup, the server ran `git clone` of the whole repository into `/opt/natyasutra`. Each deploy
runs `git fetch` and switches to the new commit. Everything in the repository is on the server,
but only a few folders are used:

| Folder on the server | Used? | For what |
|---|---|---|
| `src/admin/` | **Yes** | The admin app itself |
| `src/db/` | Yes | Creating and updating the tables (on every deploy), and the one-off legacy load |
| `src/infra/ec2/` | Yes | `deploy.sh`, and the nginx and systemd files (copied into place at setup) |
| `studio/existing-app/db.sql` | Once | The old site's data, for the legacy load |
| `src/react/`, `src/html/`, `src/python/`, `src/migrations/` | No | Earlier skeletons. They are just files on the disk |

### There is no separate frontend

The admin has no React app. Its pages are plain HTML that the **Python backend builds and
sends** on each request:

- **Page templates**: `src/admin/app/templates/` (`login.html`, `class_detail.html`, `orders_list.html`, …). Python
  fills in the data and returns the finished HTML.
- **Styling**: one CSS file, `src/admin/app/static/admin.css`, which nginx sends directly.

Frontend and backend are the same program, in the same folder.

### What keeps it running

- **systemd**, Linux's service manager, starts nginx and the app (`natyasutra-admin`) when the
  server boots, and restarts the app if it crashes.
- On each **deploy**, GitHub asks the server to run `deploy.sh`, which updates the clone to the
  new commit, installs any new Python packages, applies any new table changes to RDS, and
  restarts the app. The new code serves the next request.

### How it knows which page to show

By the **path** in the address (the part after the domain, such as `/classes`) and whether the
browser is **viewing** a page (`GET`) or **submitting a form** (`POST`). Two programs look at it
in turn.

**Step 1: nginx sorts the request.** Its config
(`/etc/nginx/sites-enabled/natyasutra-admin`) only looks at how the path starts:

| Path starts with | nginx does |
|---|---|
| `/static/` | Reads the file from the code folder and sends it back itself (the CSS) |
| `/login` | Checks the sign-in rate limit, then passes the request to the app |
| anything else | Passes it to the app, inside the machine (port 8000) |

**Step 2: the app picks the function.** Every page is a function with a label saying which path
and which action it handles. Sign-in, Home and search are in [admin/app/main.py](admin/app/main.py);
the other pages are in [admin/app/routes/](admin/app/routes/), one file per sidebar group (the catalogue, the
biggest group, has one file per area):

```python
@router.get("/orders/{order_id}")             # when someone VIEWS an order, run this
def order_detail(..., me = Depends(require("transaction.view"))):
    ...

@router.post("/orders/{order_id}/refund")     # when someone SUBMITS the refund form
def order_refund(..., me = Depends(require("refund.create"))):
    ...
```

FastAPI, the web framework, reads these labels at startup and builds a lookup table:

| Paths | File | What the pages are for |
|---|---|---|
| `/`, `/search`, `/login`, `/login/code`, `/logout`, `/confirm` | `main.py` | Home (what needs you today), search, sign-in, confirming it's you |
| `/items/{id}/...` | `routes/item_tabs.py` | The tabs every catalogue item shares: images, people, categories, more, sections, schedule, members, price, publishing, Latest, removing |
| `/classes`, `/workshops`, `/free/...` | `routes/classes.py` | Classes, workshops and webinars, with their details, videos, audio and price |
| `/music`, `/collections`, `/playlists` | `routes/music_and_collections.py` | Music albums, collections, projects and free video playlists |
| `/photo-gallery`, `/video-gallery` | `routes/galleries.py` | The Photo gallery and the Video gallery, in sections |
| `/products`, `/articles`, `/pages`, `/media` | `routes/products.py`, `routes/articles.py`, `routes/pages.py`, `routes/media.py` | Products, articles (Latest updates, Media coverage), pages (the tree of the site's own long reading) and the media library |
| `/people`, `/customers` | `routes/people.py` | Artists by kind (profile and kinds, biography, credits, bank, site login) and customers (profile, orders, access, activity) |
| `/orders`, `/access`, `/discounts`, `/shipments`, `/carts` | `routes/sales.py` | Orders, offline sales, refunds, access, discounts, parcels |
| `/revenue`, `/revenue/rules`, `/payouts` | `routes/money.py` | The revenue split, split rules, payouts |
| `/reviews`, `/feedback`, `/certificates` | `routes/community.py` | Review moderation, replying to feedback |
| `/insights/...` | `routes/insights.py` | Sales summary (and CSV), catalogue health, visitors |
| `/site`, `/site/pages`, `/settings/lists`, `/admins`, `/activity` | `routes/settings.py` | Page blocks, the site's fixed pages and their search-engine text, reference lists, admins and policies, activity log |

A path that matches no row gets a "not found" page.

**Step 3: the function decides what to show.** Each function:

1. **Checks who is asking.** It reads the sign-in cookie and asks the database whether that
   account is still an active admin. If not, it sends the browser to `/login`, which is why the
   main address shows the sign-in page to someone signed out. Then it checks the page's
   permission (section 6). Without it the admin sees "You don't have permission for this".
2. **Gets the data** from the database, for example the list of content items.
3. **Fills in a template** from `src/admin/app/templates/` with that data and sends back the
   finished page.

**Moving between pages.** Every link and button is just another path: **Dance classes** in the
sidebar opens `/classes/section/dance`, a class opens `/classes/42`, and **Save details** submits the form to
`/classes/42/details`. After a form, the app tells the browser where to go next (a `303`
redirect, such as "now open `/classes/42?tab=details`"), so the result is shown. Each click is a new request through the same three
steps.

The whole journey of one page:

```
Browser: https://admin-dev.natyasutraonline.com/classes
   │
   ▼
nginx (on the instance): HTTPS, rate limit, /static/ files; everything else to the app
   │
   ▼
Admin app (Python, on the instance, port 8000): signed in? fetch the data, fill the template
   │                                   ▲
   ▼                                   │
RDS MySQL (separate server) ───────────┘  answers the app's queries
```

## 1. The system at a glance

```mermaid
flowchart LR
    user["Admin's browser"]
    dns["HostGator DNS<br/>admin-dev.natyasutraonline.com"]
    gh["GitHub<br/>repo + Actions"]
    brevo["Brevo SMTP relay"]
    inbox["Admin's inbox"]

    subgraph aws["AWS ap-southeast-1, VPC natyasutra-dev-vpc"]
        subgraph pub["Public subnet"]
            ec2["EC2 natyasutra-dev-admin<br/>nginx → uvicorn/FastAPI"]
        end
        subgraph priv["Private subnets"]
            rds[("RDS MySQL 8.4<br/>natyasutra-dev-db")]
        end
        ssm["Systems Manager"]
    end

    user -- "1 name lookup" --> dns
    user -- "2 HTTPS :443" --> ec2
    ec2 -- "SQL over TLS :3306" --> rds
    ec2 -- "SMTP + STARTTLS :587" --> brevo
    brevo --> inbox
    gh -- "OIDC, then Run Command" --> ssm
    ssm -- "runs deploy.sh" --> ec2
    ec2 -- "git fetch" --> gh
```

| Part | What it does |
|---|---|
| **Browser** | The only client. Pages are server-rendered HTML forms. There is no JavaScript app and no public API. One small script, `static/admin.js`, makes filter bars apply as you choose and adds Clear filters; without it the forms still work with their Show button |
| **DNS (HostGator)** | An `A` record maps the admin host to the instance's Elastic IP |
| **EC2 instance** | Runs nginx (TLS, rate limit, static files) and the FastAPI app. Holds no data of its own |
| **RDS MySQL** | All data: accounts, roles, sign-in codes, content, audit logs |
| **Brevo** | Delivers the 6-digit sign-in codes by email |
| **GitHub** | The code, CI, and the deploy workflow |
| **Systems Manager** | Gives shells without SSH, and runs the deploy script on the instance |

## 2. The network

```mermaid
flowchart TB
    internet((Internet))
    subgraph vpc["VPC 10.0.0.0/16"]
        igw[Internet gateway]
        subgraph a["ap-southeast-1a"]
            pub1["public1 10.0.0.0/20<br/>EC2 + Elastic IP"]
            priv1["private1<br/>RDS"]
        end
        subgraph b["ap-southeast-1b"]
            pub2["public2<br/>(unused)"]
            priv2["private2<br/>(RDS subnet group)"]
        end
    end
    internet <--> igw <--> pub1
    pub1 -- "3306, only from natyasutra-dev-app" --> priv1
```

- **Public subnets** route to the internet gateway. The instance has a public address (the
  Elastic IP), so it reaches GitHub, Ubuntu's mirrors, PyPI, Let's Encrypt, Brevo and AWS
  without a NAT gateway.
- **Private subnets** have no route to the internet, and are meant for RDS. RDS needs a subnet
  group covering two zones even for a single database. On dev the console created the subnet
  group itself; check which subnets it holds under RDS, Subnet groups, and keep it to the two
  private ones for production. Either way the database was created with "Public access: No",
  so it has no public address and only the security group below decides who reaches it.
- **Security groups** are the firewall:

  | Group | Inbound | Attached to |
  |---|---|---|
  | `natyasutra-dev-app` | TCP 80 and 443 from anywhere | The EC2 instance |
  | `natyasutra-dev-db` | TCP 3306 from members of `natyasutra-dev-app` only | The RDS instance |

  There is no inbound SSH (port 22) at all. Both groups allow all outbound traffic.
- **The AWS account is shared** with other Invis systems in a different VPC. Nothing here can
  reach them, and they can't reach this VPC.

## 3. Inside the EC2 instance

Ubuntu 24.04 on a `t3.micro` (2 vCPUs, 1 GiB RAM, plus 2 GiB swap), 20 GiB encrypted disk.

```mermaid
flowchart TB
    subgraph host["EC2 instance"]
        subgraph sysd["systemd"]
            nginx["nginx.service<br/>:80, :443<br/>(root master, www-data workers)"]
            app["natyasutra-admin.service<br/>uvicorn on 127.0.0.1:8000<br/>user natya"]
            ssmagent["snap.amazon-ssm-agent<br/>(root)"]
            certbot["certbot.timer<br/>(twice a day)"]
        end
        files[("/opt/natyasutra<br/>git clone + .venv")]
        envs[("/etc/natyasutra-admin.env<br/>/etc/natyasutra-migrate.env<br/>owner natya, 600")]
        certs[("/etc/letsencrypt<br/>/etc/ssl/certs/rds-global-bundle.pem")]
    end
    nginx -- "proxy_pass" --> app
    nginx -- "/static/ read directly" --> files
    app -- "reads code" --> files
    app -- "EnvironmentFile (admin.env only)" --> envs
    ssmagent -- "runs deploy.sh as natya" --> files
    certbot -- "renews, reloads nginx" --> certs
```

### Processes

| Process | Runs as | Listens on | Started by | Notes |
|---|---|---|---|---|
| nginx | root (master), `www-data` (workers) | `0.0.0.0:80`, `0.0.0.0:443` | `nginx.service`, enabled at boot | The only thing reachable from outside |
| uvicorn (the app) | `natya` | `127.0.0.1:8000` | `natyasutra-admin.service`, enabled at boot | One process. Not reachable from outside the instance |
| amazon-ssm-agent | root | nothing (it connects out to AWS) | snap, enabled at boot | Session Manager shells and Run Command |
| certbot | root | nothing | `certbot.timer` | Renews the certificate when it is within 30 days of expiry |

Ubuntu's cloud images also run `unattended-upgrades`, which installs security updates daily.
Kernel updates need a reboot, which nothing does automatically.

### The app's service unit

[infra/ec2/natyasutra-admin.service](infra/ec2/natyasutra-admin.service):

- `User=natya`, `WorkingDirectory=/opt/natyasutra/src/admin`.
- `EnvironmentFile=/etc/natyasutra-admin.env`. systemd reads this file as root and passes the
  values to the process as environment variables. The app reads them with pydantic-settings
  ([admin/app/config.py](admin/app/config.py)).
- `uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips=127.0.0.1`.
  The proxy flags make the app trust `X-Forwarded-For` and `X-Forwarded-Proto` from nginx only,
  so it sees the visitor's real address and knows the request came over HTTPS.
- `Restart=on-failure`, `RestartSec=3`: if the process crashes, systemd starts it again after
  3 seconds.
- Hardening: `NoNewPrivileges`, `ProtectSystem=strict` (the whole filesystem is read-only to the
  app), `ProtectHome`, `PrivateTmp`. The app writes nothing to disk: all state is in MySQL.
- Logs: stdout and stderr go to the journal (`journalctl -u natyasutra-admin`).

On start, the app calls `settings.check()`. With `APP_ENV=production` it refuses to start if
`SECRET_KEY` is shorter than 32 characters or `SMTP_HOST` is empty.

### nginx

[infra/ec2/nginx-admin.conf](infra/ec2/nginx-admin.conf), installed as
`/etc/nginx/sites-enabled/natyasutra-admin` (Ubuntu's default site is removed):

| Request | What nginx does |
|---|---|
| `http://…/.well-known/acme-challenge/…` | Serves files from `/var/www/html` (Let's Encrypt renewals) |
| any other `http://…` | `301` to the same URL on `https://` |
| `https://…/static/…` | Serves `src/admin/app/static/` directly, cached 7 days. The app isn't involved |
| `https://…/login…` (`/login`, `/login/code`) | Rate limit per client address: 10 a minute, burst 5, then `429`. Then proxied to the app |
| `https://…` anything else | Proxied to `127.0.0.1:8000` |

Every HTTPS response gets `Strict-Transport-Security` (1 year), `X-Content-Type-Options:
nosniff`, `X-Frame-Options: DENY` and `Referrer-Policy: same-origin`. Request bodies are limited
to 1 MB. TLS 1.2 and 1.3 only.

### Files and permissions

| Path | Owner, mode | Read by | Holds |
|---|---|---|---|
| `/opt/natyasutra` | `natya` | the app, `deploy.sh` | The git clone, checked out at the deployed commit |
| `/opt/natyasutra/src/admin/.venv` | `natya` | the app | Python 3.12 and the packages in `requirements.txt` |
| `/etc/natyasutra-admin.env` | `natya`, `600` | systemd (for the app) | `natya_app` database URL, `SECRET_KEY`, Brevo SMTP login and key, sender, PIN and session settings |
| `/etc/natyasutra-migrate.env` | `natya`, `600` | `deploy.sh`, the legacy load | `natya_migrate` database URL (and the legacy URL until it is removed) |
| `/etc/ssl/certs/rds-global-bundle.pem` | root | the app, `mysql` | Amazon's CA certificates, to verify the database's TLS certificate |
| `/etc/letsencrypt/live/<host>/` | root | nginx | The site's certificate and private key |
| `/etc/sudoers.d/natya` | root, `440` | sudo | Lets `natya` run exactly two commands as root: restart the app, and show its status |

The app never sees the migration password: its service only loads `natyasutra-admin.env`.

### Users on the instance

| User | Purpose |
|---|---|
| `natya` | System user without a login shell. Owns the code and settings, runs the app and deployments |
| `ssm-user` | Created by Session Manager for people's interactive shells. Has sudo |
| `www-data` | nginx workers |
| `root` | nginx master, the SSM agent, certbot |

### After a reboot

nginx, the app, the SSM agent and the certbot timer all start by themselves, the swap file is
mounted from `/etc/fstab`, and the Elastic IP stays attached. Nothing has to be done by hand.

## 4. What happens on a request

Example: an admin opens `https://admin-dev.natyasutraonline.com/classes`.

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant N as nginx (EC2)
    participant A as FastAPI app (EC2)
    participant D as RDS MySQL

    B->>N: HTTPS GET /classes (cookie natya_admin)
    Note over N: TLS ends here. Adds security headers.
    N->>A: HTTP to 127.0.0.1:8000 + X-Forwarded-For/Proto
    Note over A: SessionMiddleware checks the cookie's signature
    A->>D: SELECT the account (still active?)
    A->>D: SELECT its roles (admin or superadmin, not revoked?)
    alt not signed in, or access removed
        A-->>B: 303 to /login (session cleared)
    else signed in
        A->>D: SELECT the content items
        A-->>N: HTML page (Jinja2 template)
        N-->>B: HTTPS response
    end
```

1. **DNS**: the browser resolves the host to the Elastic IP.
2. **TLS**: nginx ends TLS with the Let's Encrypt certificate. HSTS tells the browser to use
   HTTPS only for the next year.
3. **Proxy**: nginx forwards the request over plain HTTP to the app on the same machine.
4. **Session**: Starlette's `SessionMiddleware` reads the `natya_admin` cookie. The cookie holds
   the session data itself (the account ID, the CSRF token, flash messages), **signed** with
   `SECRET_KEY` so it can't be altered. It is not encrypted, so it holds nothing secret. The
   cookie is `HttpOnly`, `SameSite=Lax`, `Secure` in production, and expires after
   `SESSION_HOURS` (8).
5. **Access check**: every page except the sign-in pages calls `current_admin`, which loads the
   account and its roles **from the database on every request**. Removing someone's access or
   suspending their account takes effect on their next click, not when their cookie expires.
6. **Database**: SQLAlchemy keeps a small connection pool to RDS (`pool_pre_ping` and a
   30-minute recycle, because MySQL closes idle connections). The connection uses TLS and
   verifies the server against the RDS CA bundle. The app connects as `natya_app`, which can
   only read and write rows.
7. **Forms**: every `POST` carries a CSRF token that must match the one in the session
   (constant-time comparison). Otherwise the app answers 400, "This form has expired".
8. **Response**: the app renders a Jinja2 template. Errors render `error.html`. FastAPI's
   automatic `/docs`, `/redoc` and `/openapi.json` pages are turned off.

## 5. Sign-in

There are no passwords. An admin enters their email address and receives a 6-digit code. Customers will sign in
to the new site the same way (decided 2026-12-10), so accounts store no password.

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant A as App
    participant D as MySQL
    participant M as Brevo
    participant I as Inbox

    B->>A: POST /login (email, CSRF token)
    A->>D: Find the account. Active? Has admin or superadmin role?
    alt no, or not an admin
        A->>D: Log the attempt (unknown_account / suspended / not_admin)
    else yes
        A->>D: Void any unused code. Store HMAC(code), expiry now+10 min
        A->>D: Log pin_sent
        A->>M: SMTP: "Your NatyaSutra sign-in code is 123456"
        M->>I: Email
    end
    A-->>B: 303 to /login/code, the same message either way
    B->>A: POST /login/code (code, CSRF token)
    A->>D: Latest unused code: expired? 5 wrong tries already?
    A->>A: Compare HMAC(code) in constant time
    alt right
        A->>D: Mark the code used, set last_login_at, log pin_ok
        A-->>B: New session with admin_id, 303 to /
    else wrong, expired or locked
        A->>D: Count the try, log pin_wrong / pin_expired / pin_locked
        A-->>B: "That code is not right, or it has expired"
    end
```

The rules, from [admin/app/auth.py](admin/app/auth.py) and
[admin/app/security.py](admin/app/security.py):

| Rule | How |
|---|---|
| Only admins can get a code | The account must be `active` and hold an unrevoked `admin` or `superadmin` role |
| Nobody can find out who has an account | `/login` shows the same message whether or not a code was sent |
| The code is unpredictable | `secrets.randbelow(1_000_000)`, zero-padded to 6 digits |
| The code is never stored | Only `HMAC-SHA256(SECRET_KEY, "pin:<account id>:<code>")` is stored, so a code only works for the account it was sent to |
| Codes expire | After `PIN_TTL_MINUTES` (10) |
| One code at a time | Asking for a new code voids the previous one |
| Guessing is limited | After `PIN_MAX_ATTEMPTS` (5) wrong entries the code is locked. nginx also limits `/login` requests per address |
| If the email fails, the code is voided | The user sees the error page and nobody holds a code they never received |
| Every step is recorded | `log_login_attempts`: the outcome, the address tried, a keyed hash of the client IP (not the IP itself), the user agent |
| A fresh session on success | The session is cleared and recreated with only `admin_id` and a new CSRF token |

**Development mode** (`APP_ENV=development` and an empty `SMTP_HOST`) writes the code to the
log instead of emailing it. CI uses this. In production the app refuses to start that way.

## 6. Roles, permissions and policies

The schema has four roles (`customer`, `contributor`, `admin`, `superadmin`). The admin app lets
in `admin` and `superadmin`. What each may do is worked out in [admin/app/perms.py](admin/app/perms.py):

- A **superadmin** has every permission.
- An **admin with one or more policies** (`usr_policy_assignments`) has exactly the permissions of
  those policies (`usr_policy_permissions`). Policies are seeded in
  [db/ddl/006_access_seed.sql](db/ddl/006_access_seed.sql) and
  [db/ddl/015_admin_permissions.sql](db/ddl/015_admin_permissions.sql): catalogue manager, content
  editor, finance, support, moderator.
- An **admin with no policy** has every permission that is not sensitive. This keeps the existing
  admins working, and a superadmin narrows someone down by giving them a policy.

**Sensitive permissions** are changing prices, refunds, payout approval, revenue rules, bank
details (adding, and seeing a full number) and admin access. They also need a **fresh
confirmation**: a sign-in, or an emailed code entered at `/confirm`, in the last 10 minutes.
Otherwise the change is stopped and the admin is sent to `/confirm` first.

The sidebar shows only the pages the admin may open. A page's check runs on every request, so
taking a policy away takes effect at once.

Other safeguards:

- The person who requests a payout can't approve it.
- Nothing is deleted: content is archived, accounts are closed, prices and split rules are
  replaced with new rows, and roles and policies are revoked with a date.
- Every change writes `log_admin_actions` or `log_content_changes`. See them on `/activity`.

Safeguards on `/admins`: you can't remove yourself, and the last superadmin can't be removed.
Roles are revoked by setting `revoked_at`, never deleted, so the history stays.

The admin accounts on dev came from the legacy load: the old site's `tb_admin` superadmin and
the staff listed in `SEED_ADMINS` in [db/migrate_legacy.py](db/migrate_legacy.py).

## 7. The database

One RDS MySQL 8.4 instance with two databases and three users.

| Database | Contents |
|---|---|
| `natyasutra` | The app's tables (below), plus `schema_migrations` |
| `natya_legacy` | The old site's dump, loaded once for the migration. To be dropped |

| MySQL user | Rights | Used by |
|---|---|---|
| `natya_app` | `SELECT, INSERT, UPDATE, DELETE` on `natyasutra` | The running app |
| `natya_migrate` | `ALL` on both databases | `deploy.sh` (schema changes) and the legacy load |
| `admin` | RDS master | Only to create the above |

Both app users are created with `REQUIRE SSL`: MySQL refuses them over an unencrypted
connection.

### Tables

Prefixes group the tables: `usr_` people and access, `cnt_` content, `dim_` fixed lists,
`log_` audit trails.

| File | Tables | Used by the admin app today |
|---|---|---|
| [db/ddl/001_auth.sql](db/ddl/001_auth.sql) | `usr_accounts`, `usr_account_roles`, `usr_login_pins`, `log_login_attempts`, `usr_contributors`, `usr_contributor_links`, `log_admin_actions` | Accounts, roles, codes, sign-in log, contributors, admin changes |
| [db/ddl/002_content.sql](db/ddl/002_content.sql) | `dim_*` (languages, categories, levels, track types, article types, contributor roles, attribute keys, section types), `cnt_item` and its detail tables (`cnt_collection`, `cnt_media`, `cnt_article`, `cnt_membership`, sections, subtitles, media links, contributors, categories, prices, tags, attributes, stats), `log_content_changes` | All of it: Catalogue pages, Settings > Lists |
| [db/ddl/003_seed.sql](db/ddl/003_seed.sql) | Rows for the fixed lists | Settings > Lists |
| [db/ddl/004_people.sql](db/ddl/004_people.sql) | Customer profiles, interests, contributor profiles, biographies, social links, dance forms, bank accounts | Customers, Artists |
| [db/ddl/005_access_control.sql](db/ddl/005_access_control.sql), [006](db/ddl/006_access_seed.sql), [015](db/ddl/015_admin_permissions.sql) | Permissions, policies and who holds them | Admins and policies, every permission check |
| [db/ddl/007_commerce.sql](db/ddl/007_commerce.sql) | Products, carts, orders and their lines, payments, status history, access (`txn_entitlement`), coupons, delivery addresses, shipments | Products, Orders, Access, Coupons, Shipments, Carts |
| [db/ddl/008_revenue.sql](db/ddl/008_revenue.sql) | Deduction heads, split rules, revenue per sale, payouts | Revenue, Split rules, Payouts |
| [db/ddl/009_engagement.sql](db/ddl/009_engagement.sql) | Events, ratings and reviews, feedback, certificates | Reviews, Feedback, Certificates |
| [db/ddl/010_composer.sql](db/ddl/010_composer.sql), [011](db/ddl/011_composer_seed.sql) | Page zones, layouts, blocks, slots, variants, call-to-action styles | Page blocks |
| [db/ddl/012_archive.sql](db/ddl/012_archive.sql) | Legacy rows kept for reference | |
| [db/ddl/013_context_intent.sql](db/ddl/013_context_intent.sql), [014](db/ddl/014_context_seed.sql) | Visitors, visits, learner profiles, learning states, referral sources | Visitors |
| [db/ddl/016_admin_indexes.sql](db/ddl/016_admin_indexes.sql) | No new tables: indexes on the columns the admin lists sort by (newest first) | Every list page and the sales reports |
| [db/ddl/017_media_roles.sql](db/ddl/017_media_roles.sql) | No new tables: `cnt_item_media` can also hold a video, a trailer or an extra image | Images tab on every item |
| [db/ddl/018_class_sections.sql](db/ddl/018_class_sections.sql) | Class sections (`dim_class_area`); a class's section, format (class, workshop, webinar), how a workshop is attended and its venue; category kinds become text | Dance, Music and Culture classes, Workshops, Free, Settings > Lists > Class sections |
| [db/ddl/020_catalogue_review.sql](db/ddl/020_catalogue_review.sql) | Free video playlists (`cnt_collection.kind = 'video_playlist'`); the wait before buyers can download a class's practice audio (per section, 14 days, and per class); a class's single trailer column goes (a class can have several trailers); "Culture classes" named Culture; teacher and artist pages get a publish state and date | Audio tab, Free, Publish card, Settings > Lists > Class sections |
| [db/ddl/021_second_review.sql](db/ddl/021_second_review.sql) | Headings and smaller headings in titled sections (`heading_level`); the hand-picked Latest list (`cnt_latest`) | Latest, an article's sections, a class's Latest card |
| [db/ddl/022_programme_addresses.sql](db/ddl/022_programme_addresses.sql) | A programme's web address (`dim_level.slug`), kept from the old site's listing pages | Programmes |
| [db/ddl/023_third_review.sql](db/ddl/023_third_review.sql) | Culture renamed Beyond Dance; Latest loses its hand-set order (newest first by `added_at`); search-engine title, description and share picture for gurus and artists and for programmes (whose description becomes long text); the site's fixed pages and their search-engine text (`cnt_site_page`) | Beyond Dance, a class's Latest card, a guru's Profile, Programmes, Site SEO |
| [db/ddl/024_dance_music_galleries.sql](db/ddl/024_dance_music_galleries.sql) | Galleries split into Photo gallery and Video gallery sections (`photo_gallery`, `video_gallery`) with their order (`cnt_collection.sort_order`); Instagram as a video source; a music category's web address, search-engine text and share picture (`dim_category`); the two gallery pages in `cnt_site_page` | Photo gallery, Video gallery, Music > Categories, Site SEO |
| [db/ddl/025_artists.sql](db/ddl/025_artists.sql) | Kinds of artist (`usr_contributor_area`: one row per section an artist works in, with their main category and, for dance, their guru level); a person merged into another (`usr_contributors.merged_into_id`); what a section calls its things (`dim_class_area.item_noun`, "series" in Beyond Dance); Music's list named "Music category" | Artists, a class section's list and Add form |

`cnt_item` is the one table every piece of content has a row in (a class or course, a video
or track, an article, a product), with its kind, slug, title, status
(`draft`/`review`/`published`/`archived`) and visibility (`public`/`members`/`hidden`).
Detail tables hang off it.

**Audit trail.** Every content save writes one `log_content_changes` row with the fields that
changed, before and after, and the action (`update`, `publish` or `archive`). Adding or
removing an admin writes a `log_admin_actions` row. Every sign-in step writes a
`log_login_attempts` row.

### Schema changes

[db/migrate.py](db/migrate.py) applies the files in `db/ddl/` in name order. Each file is
recorded in `schema_migrations` when it succeeds, so it never runs twice. To change the schema,
add a new numbered file (`004_….sql`); never edit a file that has been applied. `deploy.sh`
runs this on every deploy, as `natya_migrate`. MySQL commits each `CREATE TABLE` at once, so a
file that fails halfway leaves its earlier tables behind: drop them before retrying.

### The legacy migration

Two scripts load the old site's data. Both read `natya_legacy` (the CodeIgniter site's data,
loaded from `studio/existing-app/db.sql`), apply the rules in [db/legacy_rules.py](db/legacy_rules.py),
write into `natyasutra` in one transaction, refuse to run twice, and write a report of every
row they excluded, held or want a person to check. CI runs both on real MySQL on every push.

1. [db/migrate_legacy.py](db/migrate_legacy.py): accounts, contributors, the fixed lists,
   programmes, videos, the collection, articles and prices. On dev it loaded 9,369 rows (51
   excluded, 80 held, 357 to review; `/home/natya/migration-report.json`).
2. [db/migrate_legacy_rest.py](db/migrate_legacy_rest.py): everything else the dump holds. Guru and
   artist profiles, biographies, links and dance forms; class extra sections, co-teachers, free
   classes; music albums, tracks, album prices, the audio attached to videos and listening history;
   photo and video galleries; products; projects; dance-form pages; the images, trailers and videos
   on every item; countries, states and marital statuses; the profiles of the students in the dump;
   coupons; revenue deduction heads, split rules and project payments; reviews and feedback; and the
   old site's own tables (admin users, menu, banner, settings, payments) into `cms_archive_*`.
   34,312 rows (1,403 excluded, 7 held, 81 to review; `/home/natya/migration-report-rest.json`).

**The dump has no sales.** `tb_purchase_new`, `tb_purchase_items` and `tb_transaction_log` are
empty, and it holds 3 of the old site's students. So orders, payments, access, revenue per sale,
sales payouts, carts and certificates stay empty, and 163 of 169 reviews can't load (their
students aren't there). These need a full export of the old site (open question 1).

**Files are still on the old server.** Images and photos (about 4,080 files), music tracks (568)
and the audio on videos (about 420) load with storage keys `legacy/<area>/<file name>`; the files
themselves still have to be copied over (open questions, "Legacy data: action items").
`db/repair_video_audio.py` fills in the audio keys on a database loaded before they were kept.

**A class's teacher is in `tb_programme_artist`.** `tb_programme.guru_id` is empty on 146 of 184
classes. The second load makes the first active link the main teacher when a class has none, and
the rest co-teachers. `db/repair_class_teachers.py` does the same on a database loaded before that.

**Sections, workshops and free albums** come from facts the first loads did not read: the
`tb_category` tree (dance forms; culture topics under Indian Culture and Nature; workshop kinds
under NatyaSutraLive), `tb_programme.participating_in` (online, in person, both) with the workshop
days and typed times, and `tb_music_album.album_type` (f free, p paid; the free mark wins). The rules
are in `db/class_sections.py`; the second load runs them at its end, and
`db/repair_class_sections.py` runs them on a database loaded before them.

**The sidebar and Home follow Dance and Music (2026-12-07).** NatyaSutra is first Dance and Music, so
the sidebar (`perms.NAV`) leads with them: Dance (Dance classes, with Art forms and Programmes under it;
Workshops), Music (Albums, with Categories under it; Music classes when that section is on), Beyond
Dance (its Series), Free (each section's free videos, and Music albums), Gallery (Photo gallery, Video
gallery), then Content, People (Artists, Customers), Sales, Money, Community, Insights,
Site and Settings. A page's sub-pages show under it only while you are in that part, as in Shopify or
WordPress, so the sidebar stays short as it grows. Dance, Music, Beyond Dance, Free and Gallery are always
open; the other groups fold shut unless you are in them, and stay as you left them (`admin.js`). The
link lit up is the one whose address is the longest start of the page's (`web.nav_current`). Home
leads with what is live: Dance (classes, videos, practice audios; workshops and what is not live yet
in small type), Music (albums, tracks) and each other section (`reports.section_numbers`,
`music_numbers`), then what needs doing, sales and recent changes.

**Class sections are data, not code.** The sidebar lists every active row of `dim_class_area`: Dance
classes in Dance, Music classes in Music, and any other (Beyond Dance, or one added later) as a group of
its own. Each section says what its things are called (`item_noun`): Dance has classes, Beyond Dance
has series, and the sidebar, list, Add form and Home use that word. A superadmin adds a section (say, Yoga classes) in Settings > Lists > Class
sections, with the kind of category its classes use, and it appears in the sidebar, in Free and in the
class form at once. Workshops and webinars are a class's format, listed together under Workshops
whatever their section.

**Free.** A class is never free, in any section: the Pricing tab refuses Free for a class (workshops
and webinars can be free). Paid is a property of the class, not of its videos: its lessons are on
Vimeo and only buyers watch them. Its only free part is its trailers: the class's YouTube videos, as
many as it needs. So in a class a video is a trailer exactly when it is on YouTube; there is nothing
to tick, and `cnt_membership.is_preview` is kept in step with the video's source for the site.
Free content is free videos on YouTube, grouped in free video playlists, each in a section; a
playlist takes only YouTube videos. Free is its own sidebar group, always open: one page per active
section (`/free/{code}`: its free playlists, plus any free workshop or webinar) and one for free albums
(`/free/albums`, whose current price is free). Old `/free?tab=` links redirect.

**Artists.** Everyone is an artist (`app/people.py`). "Guru" is the live site's word for a dance
artist. An artist is one or more kinds, one per section (`usr_contributor_area`): a Dance artist, a
Music artist, a Beyond Dance artist, and a kind for any section added later. Each kind has the
artist's main category from that section's list (their main dance form, music category or topic:
only the main one is shown), and a dance artist has a level: Veteran Guru, Contemporary Guru or Art
Practitioner. Producers (companies) are their own kind (`contributor_type` 'producer'; the loader's
'guru' and 'artist' values are kept but not shown). "Can be chosen" (`status`) says whether they can be
picked as a teacher (a class's teacher is an artist of its section's kind) or credited on new work;
their page's Live state is apart. A record merged into another (`merged_into_id`) is not listed, and
its address leads to the one kept. The old per-artist category list (`usr_contributor_categories`)
stays in the database as a hint for choosing the main one.

**No separate media library.** Videos, audio, tracks and pictures are added where they are used: a
class's Videos and Audio tabs, an album's Tracks, a playlist's Videos, a gallery section, an item's
Images (title and link; it is live with what it is in). `/media` stays as a list to find and check
them, reached from search and Insights, not from the sidebar.

**Publishing.** Saving never publishes. Every item on the site has a Publish card (`app/publishing.py`):
Publish now, Schedule for a date and time, or Unpublish; teacher and artist pages too (their own
`profile_status`, apart from `status`, which says whether they can be credited). The public site must
show a catalogue item only when
`status = 'published' AND (published_from IS NULL OR published_from <= now) AND (published_to IS NULL OR published_to > now)`,
with now in India time: publish dates are India time (Asia/Kolkata), like workshop dates and the old
site's dates. A future `published_from` is a scheduled item, which goes live by itself, with no
background job. An empty `published_from` on a live item means the old site kept no date.

**A class's videos.** Each class has its own videos: a new one is added on the Videos tab with its
title and link (Vimeo for a lesson, YouTube for a trailer), or copied from another class, which
makes a separate video with the same title and link. A new video is live with its class when the
class is live, otherwise Not live until the class is published.

**Music.** The sidebar says Music. An album has tracks (members) and videos (`cnt_item_media` role
`video`, in order), which are YouTube links and free to watch. An album that was never sold can be
deleted; one that was sold can be removed from the site.

**Music categories.** Music > Categories (`app/musiccats.py`) is the old site's category tree, kept
whole and grouped: styles (Classical, Folk, Traditional), the instruments under Classical (Veena,
Flute, Violin, Vocal, Mrudangam, Ghatam), languages under Language, and Composer. A category is a
`dim_category` row of domain `music`, at most one level deep, with its old web address (`slug`, from
`tb_music_category.filename`), search-engine text and share picture; the public site must keep those
addresses. Albums are put in them on their Categories tab and can be in several.

**The Photo gallery and the Video gallery.** Each is a page of the site made of sections
(`app/galleries.py`): a section is a collection of kind `photo_gallery` or `video_gallery` (the old
`tb_pgallery` and `tb_vgallery`), with its own text, event dates, publish state and search-engine text,
and its place on the page (`cnt_collection.sort_order`, lower first; a new one goes to the top, as the
old site showed its newest first). A section holds photos, or videos, in order, each with a title and
a description, edited in place on its Photos or Videos tab. A video is a YouTube link or an Instagram
reel (`cnt_media.source` `instagram`). A photo is added by its picture's link: uploading needs file
storage, not set up yet, and the old photos' files are still on the old server (`legacy/gallery/...`).
A section needs a photo or video to go live, and publishing it offers to publish them too. The old
`/galleries` addresses redirect.

**Getting back.** The back link at the top of a page goes to the page it was opened from, as it was
left (its search, filters and tab), and the main Save buttons have a "Save and go back" partner that
returns there (`app/trail.py`). The session keeps a short trail of pages, each placed after the page its
link was clicked on (the browser's Referer, same site only; nginx sends `Referrer-Policy: same-origin`),
so the browser's Back button and several browser tabs do not mix it up. A sidebar page starts a new
trail. A page opened from a bookmark shows its usual back link. Only pages you choose to open are
steps: a page the app sends you to by itself (signing in, "Confirm it's you", an error page; the list is
`trail.PASSING`) is passed through, never a step or a way back, and leaves the trail as it was, so going
back from it, confirmed or not, lands where you would have been without it. The trail holds each page
once, so a back link can never lead into a loop (a test walks back links and checks this). Once
confirmed, the browser's Back button to the confirm page goes straight on to the page it was for. A form
shown again with a mistake keeps its back link. An "Add" form (an address ending in /new) is used up once something is added with it: the new page takes its place in the trail, so it, "Save and go back" and deleting it return to the list it was added from, never to an empty Add form. An error page links back to the page whose link led there. A deleted item is shown as text, not a link, on the home page, in Activity and in "Where it is used". Deleting a class or an album returns to
the list it was opened from. A mistake on a "new" form shows the form again with what was typed.
Free has a Removed list per section (and for music albums), like the class lists: a free playlist or
album removed from the site is kept there (a removed free album is never listed under Music), and can be
published again or, if nothing depends on it, deleted.

**Latest.** "Show in Latest" is a tick box on each class, workshop, webinar and music album
(`cnt_latest`, `app/latest.py`); there is no Latest page to arrange (since 2026-12-07). A new one
starts ticked; untick it to keep it out. The site lists the ticked ones newest first (`added_at`):
one ticked before it is published moves to the top the first time it is published (now or
scheduled). Each can have a show-until date (India time). The site shows one only while it is live
and before that date. The class lists have an "In Latest" filter and a Latest badge. It replaced
the old site's What's new list, copied in its order.

**Search engines and sharing.** Every page of the site has a title and a description for search
engines and a share picture (WhatsApp, Facebook): a class, album, article or product on its item
(`meta_title`, `meta_description`, the media role "Social share"); an art form on its page item;
a guru or artist and a programme on their own rows (the share picture as a link); and the site's
fixed pages (Home, Dance classes, Gurus, Shop...) in `cnt_site_page`, edited under Site > Pages
and SEO, keyed by their address on the site. Left empty, the site uses the page's name and short
description. The old site's search-engine text for gurus, artists and programmes was copied in.

**Rich text.** Descriptions, section texts, article bodies and biographies are rich text: bold,
italic, links and bulleted or numbered lists, nothing else. The admin's editor (`admin.js`, on any
`textarea[data-rich]`) cleans what is pasted, and the server keeps only those tags
(`app/richtext.py`: `p br strong em a ul ol li`, links only to `https://`, `http://`, `mailto:` or
an address on the site), so the stored HTML is safe to show as it is. Short descriptions and
search-engine text stay plain text. Old plain text is shown as paragraphs.

**Long text and Pages.** An item's text after its opening is titled sections; a section is a heading
(`heading_level` 1) or a smaller heading under the one before (2). Articles are news only: Latest updates
and Media coverage. Pages (2026-12-10) are the site's own long reading, in a tree (`cnt_page`: the parent
page, the place among its neighbours, and for a top page the collection or project it belongs to). The
old site's Gita Govinda pages are such a tree: Epic, under the Gita Govinda collection, and 35 pages
under it, four levels deep, each with its old address (`gita-govinda/epic/<slug>`) as its slug. The
public site must answer those old addresses with the same pages. (On 6 December they had been folded
into three long articles; 035_pages.sql and 036_drop_page_copies.sql brought the tree back.)

**Art forms and programmes.** Every class is filed under an art form and a programme, each managed
on its own sidebar page (`app/artforms.py`). An art form (Kathak, Odissi...) is a `dim_category` row
of domain `dance` inside the top-level "Dance" row, plus its public page: the `cnt_collection` of kind
`category` pointing at it, with its text, sections (banner text, mudra, quote), pictures and publish
state. `/art-forms/{id}` shows both as one thing, with its classes and the artists whose main art form it is;
the page's address under Collections redirects there, and Collections lists only topic pages
(Ayurveda, Heritage...). A new art form gets its page at once, Not live. A programme (Beginners,
Master Class, Padam/Javeli...) is a `dim_level` row, one per class, with the address of its old
listing page (`slug`: beginners-course, master-class...); the public site must keep those addresses.
Both can be added from the class form and come back to it. Hidden ones (`is_active` 0) stay on the
classes that have them but are not offered for others: the old duplicates, the workshop kinds the
old site filed as dance forms (a workshop records them in its format and how people attend), the
"Workshop / Webinar" programme and the Gita Govinda sub-levels. Beyond Dance topics and music styles are
still edited in Settings > Lists > Categories.

**Class audio.** A class's practice audio is media (type audio) linked with role `audio`, in order.
Buyers listen at once and can download from `audio_download_after_days` after buying: the class's
own number, else its section's (14). The public site enforces the wait from the purchase date.

The first catalogue review (2026-12-06) is applied to the loaded data by `db/catalogue_review.py`:
the second load runs it at its end, and `db/repair_catalogue_review.py` on a database loaded
before it. It moves the audio the first loads attached to videos (they read `tb_music.item_type` 1,
a programme, as a video), turns the old free classes and the free Culture class "India: Our
Heritage, Our Pride" into free video playlists, deletes the Neela Varnam draft, sets live dates from
the old site, publishes the teacher and artist pages that were public, and gives each class trailer
its YouTube link (the old site kept it in `tb_video`'s trailer field, so the first loads made each
trailer a video with no link). The second review (same day, same script) turns the old site's
long pages into articles with headings (above) and copies the old What's new list into Latest.
Once, on 2026-12-07, it gives programmes their old addresses and order and hides the old leftovers
(above). The third review (2026-12-07) copies the old site's search-engine text for gurus, artists and
programmes where it is empty here. The fourth review (2026-12-07) puts the gallery sections in the old
site's order, gives the video gallery's Instagram reels their links (the first load could not read the
embed markup), and gives music categories their old addresses and search-engine text. The fifth review
(2026-12-07) merges the two people the old site kept twice (as a guru and as a music artist: Dr Deepti
Omchery Bhalla and Dr Rajashree Warrier) into their guru record, and, once, sorts everyone into kinds:
gurus are Dance artists (unless they only have Beyond Dance topics), people with Beyond Dance topics
Beyond Dance artists, music artists Music artists; the main category is set where they had exactly one,
and the old site's senior artists are Veteran Gurus, the other dance artists Contemporary Gurus.
Producers and the old "other artists" (people paid for class music) are left for the team.

The rules behind both loads are in `studio/docs/content-model.md`, section 6.

## 8. Deploying a change

```mermaid
sequenceDiagram
    autonumber
    participant Dev as Developer
    participant GH as GitHub Actions
    participant STS as AWS STS
    participant SSM as Systems Manager
    participant EC2 as Instance (deploy.sh)
    participant DB as RDS

    Dev->>GH: git push origin v1
    GH->>GH: CI: unit tests, MySQL 8.4 run, EC2 file checks, frontend builds
    GH->>STS: OIDC token (sub = this repo + environment admin-dev)
    STS-->>GH: Temporary credentials for natyasutra-dev-github-deploy
    GH->>SSM: send-command AWS-RunShellScript on the instance
    SSM->>EC2: sudo -u natya deploy.sh <commit>
    EC2->>EC2: git fetch, checkout <commit>, pip install
    EC2->>DB: db/migrate.py as natya_migrate
    EC2->>EC2: systemctl restart natyasutra-admin, wait for /login
    EC2-->>SSM: output, exit code
    GH->>SSM: poll get-command-invocation until done
    GH->>EC2: curl https://<host>/login, require HSTS
```

[.github/workflows/deploy.yml](../.github/workflows/deploy.yml), on every push to `v1`
(environment `admin-dev`) or `main` (`admin-production`):

1. **CI first** ([ci.yml](../.github/workflows/ci.yml)): the unit tests; on a real MySQL 8.4,
   the schema (twice, the second run must change nothing), a check that `natya_app` cannot
   change the schema, the legacy load, and a sign-in and edit as `natya_app`; shellcheck on
   `deploy.sh`, the env examples read by bash, `nginx -t` on the config; and both frontend
   builds. Any failure stops the deploy.
2. **AWS sign-in without keys**: GitHub issues a short-lived OIDC token naming the repository (by
   its permanent IDs) and the environment. AWS exchanges it for temporary credentials only if
   the role's trust policy matches. The environment only accepts its own branch, so only `v1`
   can deploy to dev.
3. **What the role allows**: run `AWS-RunShellScript` on that one instance, and read command
   results. Nothing else.
4. **On the instance**, the SSM agent runs (as root) `sudo -u natya
   /opt/natyasutra/src/infra/ec2/deploy.sh <commit>`. As `natya`, the script:
   1. `git fetch`, then `git checkout --detach <commit>`: the exact commit CI tested.
   2. `pip install -r src/admin/requirements.txt`.
   3. Loads `/etc/natyasutra-migrate.env` and runs `db/migrate.py` as `natya_migrate`.
   4. `sudo systemctl restart natyasutra-admin`, the one root action its sudoers rule allows.
   5. Polls `http://127.0.0.1:8000/login` for up to 20 seconds. If the app doesn't answer, it
      prints the service status and fails.
5. **The workflow** polls Systems Manager every 5 seconds (up to about 11 minutes), prints the
   script's output, and fails unless the status is `Success`.
6. **Smoke test**: it fetches the public `/login` and requires HTTPS with the HSTS header.

A restart takes a second or two, during which nginx answers `502`. One deploy runs at a time
per branch (`concurrency` in the workflow).

You can also deploy by hand from a Session Manager shell:
`sudo -u natya /opt/natyasutra/src/infra/ec2/deploy.sh origin/v1` (or a commit).

## 9. Security, layer by layer

| Layer | Protection |
|---|---|
| Network | Only 80 and 443 are open on the instance. No SSH port. The database has no public address and accepts only the app's security group |
| Shell access | Session Manager only: needs AWS console sign-in and IAM permission, and is logged by AWS. No SSH keys exist |
| Transport | HTTPS with HSTS for browsers; TLS (verified) between the app and MySQL; STARTTLS to Brevo; HTTP only on the loopback between nginx and the app |
| Abuse | nginx limits `/login` per address. Codes lock after 5 wrong tries and expire after 10 minutes. The sign-in form doesn't reveal which addresses exist |
| Sessions | Signed cookie, `HttpOnly`, `Secure`, `SameSite=Lax`, 8 hours. Access re-checked against the database on every request |
| Forms | CSRF token on every `POST` |
| Browser | `X-Frame-Options: DENY` (no framing), `nosniff`, `Referrer-Policy: same-origin`. Jinja2 escapes all output |
| Database rights | The app's user can't change the schema. The migration password is only in a file the app doesn't load |
| Secrets | Two `600` files on the instance; the deploy role ARN in a GitHub environment secret. No secrets in the repository, and no AWS keys anywhere |
| Process | The app runs as an unprivileged user, on a read-only filesystem, listening on localhost only |
| Deploy | Only the matching branch and environment can assume the deploy role, and it can only run a command on one instance |
| Data at rest | RDS and the EC2 disk are both encrypted with AWS-managed keys. Sign-in codes are stored only as keyed hashes, IPs only as keyed hashes |
| Audit | Sign-in attempts, content changes and admin changes are logged in MySQL. Run Command history is kept by AWS |

## 10. Failure and recovery

| What fails | What happens | What to do |
|---|---|---|
| The app crashes | systemd restarts it after 3 seconds. nginx answers `502` meanwhile | `journalctl -u natyasutra-admin` |
| The app won't start (bad settings) | `502` on every page | `systemctl status natyasutra-admin`, check `/etc/natyasutra-admin.env` |
| A deploy fails at `pip` or the schema | The workflow goes red. The code on disk is the new commit, but the running app is still the old one until a restart | Fix and push, or deploy the previous commit by hand |
| A deploy fails at the restart check | The new commit is on disk and the app isn't answering | Deploy the previous commit: `deploy.sh <previous-commit>` |
| The database is unreachable or stopped | Pages show an error. `pool_pre_ping` reconnects once it's back | RDS console: status, and the security groups |
| Brevo fails | Requesting a code shows an error page, and that code is voided | `journalctl` for the SMTP error, Brevo's dashboard, the 300-a-day limit |
| The instance is lost | The site is down. No data is lost: it is all in RDS | Rebuild with [infra/ec2/README.md](infra/ec2/README.md) steps 3 and 5–7, using the passwords from the password manager |
| Bad data | | Restore an RDS automated backup to a new instance (point in time) |
| The certificate isn't renewed | Browsers show a warning after expiry | `sudo certbot renew --dry-run`; port 80 must stay open |

Schema changes are not rolled back by deploying an older commit. Write a new DDL file that
reverses the change.

## 11. Limits of the current design

These are deliberate for dev and worth revisiting for production:

- **One instance, one process.** No load balancer and no second instance, so a reboot or a
  deploy means a short outage. Fine for a handful of admins.
- **Single-AZ database** with short backups on dev. Production should consider Multi-AZ and 14
  days of backups, and test a restore.
- **Sign-in depends on email.** If Brevo is down or the daily limit (300) is reached, nobody can
  sign in. Dev sends from a Gmail sender, which may land in spam; production needs the
  authenticated domain.
- **Rate limiting is per IP.** People behind one office network share a limit.
- **The sign-in page is open to the internet.** Anyone can reach it and ask for codes (only
  admins receive them). The EC2 guide's plan "Cloudflare Tunnel and Access" puts an allow list
  in front and closes the instance to all inbound traffic. Planned for production, not built.
- **Pages are built for an admin's day-to-day volumes.** Measured with 300 classes, 9,000
  videos, 20,000 customers, 30,000 orders and 120,000 revenue lines (SQLite, on a laptop): list
  pages take under 150 ms and 5 to 25 queries; a sales report or CSV over all 30,000 orders
  takes about 0.6 s. Lists page in SQL, totals are added up by the database, and per-row lookups
  are batched. One exception: the Classes list works out each class's checklist in Python, so it
  loads every class (in a fixed 8 queries). That is fine for hundreds of classes; past a few
  thousand it would need the checklist stored on the class.
- **No central monitoring or alerts.** Logs are on the instance (journal, nginx) and in RDS's
  error log in CloudWatch. Nobody is notified if the site goes down.
- **Times are stored in UTC** (`datetime.utcnow()`).

## 12. Where things live in the repository

| Path | What |
|---|---|
| [admin/app/main.py](admin/app/main.py) | The app, sign-in, confirming it's you, Home and search |
| [admin/app/routes/](admin/app/routes/) | The pages, one file per sidebar group |
| [admin/app/web.py](admin/app/web.py) | What every page shares: templates, CSRF, the signed-in admin, permission checks, paging, the activity log |
| [admin/app/perms.py](admin/app/perms.py) | Permissions, who has which, and the sidebar |
| [admin/app/items.py](admin/app/items.py), [classes.py](admin/app/classes.py), [catalogue.py](admin/app/catalogue.py), [articles.py](admin/app/articles.py), [pricing.py](admin/app/pricing.py) | The catalogue: collections and their contents, classes, products, media, articles, prices |
| [admin/app/people.py](admin/app/people.py) | Gurus, artists and customers, bank details |
| [admin/app/sales.py](admin/app/sales.py), [revenue.py](admin/app/revenue.py) | Orders, refunds, access, coupons, shipments; the revenue split and payouts |
| [admin/app/community.py](admin/app/community.py), [reports.py](admin/app/reports.py), [composer.py](admin/app/composer.py), [settings_svc.py](admin/app/settings_svc.py) | Reviews and feedback; reports and Home; page blocks; reference lists, admins and the activity log |
| [admin/app/forms.py](admin/app/forms.py), [fmt.py](admin/app/fmt.py) | Form fields and their checks; how money, dates and statuses are shown |
| [admin/app/auth.py](admin/app/auth.py) | Requesting and checking sign-in codes |
| [admin/app/security.py](admin/app/security.py) | Code generation, HMAC hashing, CSRF tokens, IP hashing, bank number encryption |
| [admin/app/mailer.py](admin/app/mailer.py) | Sending the code by SMTP (or logging it in development) |
| [admin/app/content.py](admin/app/content.py) | Statuses, checks shared by every form, and the content history |
| [admin/app/models.py](admin/app/models.py) | SQLAlchemy models for the tables the app uses |
| [admin/app/config.py](admin/app/config.py) | Settings and the production safety check |
| [admin/app/db.py](admin/app/db.py) | Database engine and connection pool |
| [admin/app/templates/](admin/app/templates/) | The pages (Jinja2) |
| [admin/tests/](admin/tests/) | Tests on SQLite: sign-in, classes, articles, every page, sales, revenue, payouts, permissions, and that the models match the DDL |
| [db/ddl/](db/ddl/) | The schema, one numbered file per change |
| [db/migrate.py](db/migrate.py) | Applies the schema files once each |
| [db/migrate_legacy.py](db/migrate_legacy.py), [db/legacy_rules.py](db/legacy_rules.py) | The one-off legacy load and its rules |
| [infra/ec2/](infra/ec2/) | nginx config, systemd unit, env examples, `deploy.sh`, and the build guide |
| [../.github/workflows/](../.github/workflows/) | `ci.yml` and `deploy.yml` |
| [../.github/scripts/admin_smoke.py](../.github/scripts/admin_smoke.py) | CI's sign-in and edit test against MySQL |
| `../studio/docs/` | Design documents: the content model, roles and access, decisions. These describe the target design, which is larger than what the admin app implements today |
