# NatyaSutra admin

A plain web app for the content team: sign in with an email address and a 6-digit code,
then edit classes and content, see the people credited on them, and manage who can sign in.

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
| `app/main.py` | Routes and page logic |
| `app/auth.py` | Email and 6-digit code sign-in, lock-out, expiry, and the login log |
| `app/security.py` | Code generation, keyed hashing, CSRF tokens, IP hashing |
| `app/content.py` | Listing and changing items, and writing the change history |
| `app/mailer.py` | Sends the code by SMTP (Brevo in production) |
| `app/models.py` | The tables the app reads and writes, mapped to the DDL in `db/ddl` |
| `app/templates/` | The pages. Plain HTML with Jinja2 |
| `app/static/admin.css` | Styles. No build step |
