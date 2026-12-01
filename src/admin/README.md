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
cd src/admin
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# A local MySQL 8 with the schema applied (see ../db/migrate.py):
export DATABASE_URL="mysql+pymysql://natya:natya@localhost:3306/natyasutra?charset=utf8mb4"
export SECRET_KEY="$(openssl rand -hex 32)"
uvicorn app.main:app --reload
```

With `SMTP_HOST` empty and `APP_ENV=development`, the sign-in code is written to the console
instead of being emailed.

## Tests

The tests use an in-memory SQLite database, so they need no MySQL server:

```bash
cd src
pytest admin/tests db/tests -q
```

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
