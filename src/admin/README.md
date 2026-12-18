# NatyaSutra admin

A plain web app for the content team: sign in with an email address and a 6-digit code,
then manage classes (their details, videos, trailer and prices), articles and news, the people credited on them, and who can sign in.

It is built for people who are not technical:
- Plain words everywhere ("Live on the site", not "published").
- Large text, large buttons, and one main action per page.
- Every change is saved at once and listed under "Recent changes", with who made it.
- Nothing is deleted from the screen. Items are removed by changing their status, and the record is kept.

## Sign-in

1. Enter the email address of an admin account.
2. A 6-digit code is emailed. It expires after 10 minutes and works once.
3. Enter the code. Five wrong codes lock it, so ask for a new one.

The reply to step 1 is the same whether or not the address has an account, so the form cannot be
used to discover who has access.

## Run locally

```bash
cd src
docker compose up -d                 # local MySQL 8.4 (see docker-compose.yml)

cd admin
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt  # requirements.txt plus the test tools

export DATABASE_URL="mysql+pymysql://natya:natya@localhost:3306/natyasutra?charset=utf8mb4"
(cd .. && python db/migrate.py)      # apply the schema
export SECRET_KEY="$(openssl rand -hex 32)"
uvicorn app.main:app --reload
```

There is no admin account until you add one. Either run the legacy load (see
`../infra/ec2/README.md`, step 4) or insert a superadmin by hand:

```sql
INSERT INTO usr_accounts (email, status) VALUES ('you@example.com', 'active');
INSERT INTO usr_account_roles (account_id, role) VALUES (LAST_INSERT_ID(), 'superadmin');
```

With `SMTP_HOST` empty and `APP_ENV=development`, the sign-in code is written to the console
instead of being emailed.

For the page preview under Site > Page layouts, point the admin at the public site API and the website:

```bash
export SITE_API_URL="http://localhost:8100"      # src/api; empty turns the preview off
export SITE_URL="https://www.natyasutra.com"     # for the "Open on the site" links
export PREVIEW_SECRET="$(openssl rand -hex 32)"  # the same value as the site API's SITE_API_PREVIEW_SECRET
```

With `PREVIEW_SECRET` set, "Open the preview on the site" opens the real website with drafts and switched-off
pages shown, for 2 hours, to whoever has the link (`app/preview_token.py`). Without it, the preview shows
live content only.

## Tests

The tests use an in-memory SQLite database, so they need no MySQL server:

```bash
cd src
pytest admin/tests db/tests -q
```

CI also runs everything against a real MySQL 8.4: the schema, the legacy load from the dump,
and a sign-in and edit as the row-only app user (`.github/workflows/ci.yml`).

## Layout

| Path | What it is |
|---|---|
| `app/main.py` | Routes and page logic: Classes (`/classes`), Articles (`/articles`), People, Who can sign in |
| `app/auth.py` | Email and 6-digit code sign-in, lock-out, expiry, and the login log |
| `app/security.py` | Code generation, keyed hashing, CSRF tokens, IP hashing |
| `app/classes.py` | Classes: publish checklist, details, videos, trailer, prices |
| `app/articles.py` | Articles and news: validation and editing |
| `app/content.py` | Shared labels, validation and the change history |
| `app/mailer.py` | Sends the code by SMTP (Brevo in production) |
| `app/layouts.py` | Site > Page layouts: blocks on each page template, slot fills and picks, checked by `app/fill_rules.py` |
| `app/site_preview.py` | Reads `GET /api/compose` and `/api/sitemap` from the site API for the preview |
| `app/preview_token.py` | Signed preview links for drafts, shared with the site API |
| `app/mudras.py` | Site > Mudras: check and publish the 52 seeded mudras |
| `app/models.py` | The tables the app reads and writes, mapped to the DDL in `db/ddl` |
| `app/templates/` | The pages. Plain HTML with Jinja2 |
| `app/static/admin.css` | Styles. No build step |

## Classes and articles

- **Classes** have four tabs: Details, Videos, Pricing and History. A checklist beside them shows
  what is still needed before the class can go live. A class needs a teacher, a live video and a
  price. A description, a free preview and a trailer are recommended.
- **Prices** are set by superadmins only. Admins can see them. Each save keeps the old price in the
  history.
- **A trailer** belongs to one class only, and must be a video in that class.
- **Articles and news** are a separate area. Media coverage needs a source name and a link that
  starts with https://.
