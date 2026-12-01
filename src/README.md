# NatyaSutra app

The admin app and the database work for the MySQL 8 target (InnoDB, utf8mb4) on AWS.

## Folders

| Folder | What it is | Status |
|---|---|---|
| `admin/` | The admin app: sign-in by emailed 6-digit code, content editing, people, admins | Current |
| `db/` | MySQL DDL (`db/ddl`), the schema runner (`db/migrate.py`), the legacy data load (`db/migrate_legacy.py`), and the mapping rules (`db/legacy_rules.py`) | Current |
| `infra/ec2/` | The EC2, nginx and systemd files, the env example, the deploy script, and the deployment guide | Current |
| `html/` | Static pages built with Tailwind CSS, for Cloudflare Pages | Earlier skeleton |
| `react/` | Vite and React single-page app, for Cloudflare Pages | Earlier skeleton. Calls an API that is not yet built for MySQL |
| `python/` | The earlier FastAPI service, written for PostgreSQL | Superseded by `admin/` for MySQL. Port or remove |
| `migrations/` | The earlier Alembic setup, written for PostgreSQL | Superseded by `db/ddl` for MySQL. Remove when `python/` goes |
| `infra/cloudflare/`, `infra/aws/` | Earlier Cloudflare and RDS notes | Earlier skeleton |

The GitHub Actions workflows are in `.github/workflows/` at the repository root.

## Run the admin locally

See `admin/README.md`. In short: apply `db/ddl` with `db/migrate.py`, then start the app with uvicorn.

## Deploy to EC2

See `infra/ec2/README.md`. It covers RDS MySQL, the EC2 instance, nginx with TLS, the systemd service,
the one-off legacy load, and first sign-in.

## Tests

```bash
cd src
pytest admin/tests db/tests -q
```

The tests need no MySQL server. They check the sign-in rules, the content editing, and the mapping rules.
The DDL and the legacy load have not been run against a MySQL server yet (see the notes below).

## What is verified and what is not

- Verified: the admin app's tests pass on SQLite. The mapping rules pass their tests. The DDL parses
  as MySQL with a MySQL-dialect SQL parser.
- Not verified: the DDL has not been applied to a MySQL 8 server, and `db/migrate_legacy.py` has not
  been run against the legacy dump. Run both on a staging database and check `migration-report.json`
  before production.
- Not migrated yet: music albums and tracks, galleries and their photos, products and their prices,
  page images, and the customers' login records beyond the account rows. The report lists these as
  next steps.
