# NatyaSutra app

The admin app and the database work for the MySQL 8 target (InnoDB, utf8mb4) on AWS.

For how it all fits together (the network, what runs on the EC2 instance, a request, sign-in,
the database, deploys and security), read [ARCHITECTURE.md](ARCHITECTURE.md).

## Folders

| Folder | What it is | Status |
|---|---|---|
| `admin/` | The admin app: sign-in by emailed 6-digit code; the catalogue (classes, music, galleries, collections, products, articles, media); gurus, artists and customers; orders, access, coupons and shipments; the revenue split and payouts; reviews and feedback; reports; page blocks; lists, admins and policies | Current |
| `db/` | MySQL DDL (`db/ddl`), the schema runner (`db/migrate.py`), the staff admins (`db/seed_admins.py`) and the baseline tool (`db/tools/make_baseline.py`). The old-site loads are in git under the tag `before-squash` | Current |
| `infra/ec2/` | The EC2, nginx and systemd files, the env example, the deploy script, and the deployment guide | Current |
| `html/` | Static pages built with Tailwind CSS, for Cloudflare Pages | Earlier skeleton |
| `react/` | Vite and React single-page app, for Cloudflare Pages | Earlier skeleton. Calls an API that is not yet built for MySQL |
| `python/` | The earlier FastAPI service, written for PostgreSQL | Superseded by `admin/` for MySQL. Port or remove |
| `migrations/` | The earlier Alembic setup, written for PostgreSQL | Superseded by `db/ddl` for MySQL. Remove when `python/` goes |
| `infra/cloudflare/`, `infra/aws/` | Earlier Cloudflare and RDS notes | Earlier skeleton |

The GitHub Actions workflows are in `.github/workflows/` at the repository root:

- `ci.yml` runs on pull requests and on pushes to other branches. It runs the unit tests, then the
  schema, the legacy load and a sign-in and edit against a real MySQL 8.4, checks the EC2 files
  (shellcheck, the env files, `nginx -t`), and builds the two frontends.
- `deploy.yml` deploys the admin app to EC2 through AWS Systems Manager: pushes to `v1` go to the
  `admin-dev` environment, pushes to `main` to `admin-production`. It runs `ci.yml` first. See
  `infra/ec2/README.md`, "Deploying new versions".

The frontends and the earlier `python/` API are not deployed for now.

## Run the admin locally

See `admin/README.md`. In short: apply `db/ddl` with `db/migrate.py`, then start the app with uvicorn.

## Deploy to EC2

See `infra/ec2/README.md`. It covers the VPC, RDS MySQL, the EC2 instance, nginx with TLS, the
systemd service, the one-off legacy load, Brevo email, first sign-in and the GitHub deploy, and
records what the dev environment contains.

| Environment | Branch | URL | Status |
|---|---|---|---|
| Dev | `v1` | https://admin-dev.natyasutraonline.com | Running (AWS `ap-southeast-1`), deployed on every push to `v1` |
| Production | `main` | not chosen yet | Not built |

## Tests

```bash
cd src
pip install -r admin/requirements-dev.txt
pytest admin/tests db/tests -q
```

The tests need no MySQL server. They check the sign-in rules, that every page opens, the catalogue
editing, sales, refunds, access, the revenue split, payouts, permissions and confirmation, bank
encryption, that the models match the DDL, and the mapping rules.
CI also runs the DDL, the legacy load and the app against a real MySQL 8.4 (see `ci.yml`).

## What is verified and what is not

- Verified: the admin app's tests pass on SQLite, and the mapping rules pass their tests. On MySQL 8.4
  (in CI): the DDL applies and re-runs cleanly, the legacy dump loads and migrates (about 9,400 rows),
  and the app signs in, opens every page and the first record of each list, and saves an edit as
  the row-only `natya_app` user.
- Verified on the dev environment (RDS MySQL 8.4.11, 2026-12-03): the schema applies, the legacy load
  gives the same counts as CI (9,369 rows; 51 excluded, 80 held, 357 to review), a superadmin signs in
  with an emailed code, and the GitHub deploy runs end to end.
- Not done yet: the content team's review of `migration-report.json` (excluded, held and to-review
  rows), which must happen before production.
- Not migrated yet: music albums and tracks, galleries and their photos, products and their prices,
  page images, and the customers' login records beyond the account rows. The report lists these as
  next steps.
