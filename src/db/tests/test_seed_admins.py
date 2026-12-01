"""ensure_admin_accounts creates the staff admins once, and is safe to run again.

Uses a small SQLite database with the two tables involved. Run from src/:  pytest db/tests -q
"""

import sys
from pathlib import Path

from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from migrate_legacy import SEED_ADMINS, Report, ensure_admin_accounts  # noqa: E402


def make_db():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("""CREATE TABLE usr_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', legacy_source TEXT)"""))
        conn.execute(text("""CREATE TABLE usr_account_roles (
            account_id INTEGER NOT NULL, role TEXT NOT NULL, revoked_at TEXT,
            PRIMARY KEY (account_id, role))"""))
    return engine


def test_seed_roles_sudheesh_is_superadmin_and_the_others_are_admins():
    assert SEED_ADMINS == {
        "sudheesh@invis.in": "superadmin",
        "anitha@invis.in": "admin",
        "saju@invis.in": "admin",
    }


def test_seeding_creates_active_admins_and_is_idempotent():
    engine = make_db()
    rep = Report()
    with engine.begin() as conn:
        ensure_admin_accounts(conn, SEED_ADMINS, rep)
        ensure_admin_accounts(conn, SEED_ADMINS, rep)  # second run changes nothing
        accounts = conn.execute(text("SELECT email, status FROM usr_accounts ORDER BY email")).all()
        roles = conn.execute(text(
            "SELECT COUNT(*) FROM usr_account_roles WHERE role IN ('admin','superadmin') AND revoked_at IS NULL")).scalar()
        superadmins = conn.execute(text(
            "SELECT email FROM usr_accounts a JOIN usr_account_roles r ON r.account_id = a.id "
            "WHERE r.role = 'superadmin' AND r.revoked_at IS NULL")).all()
    assert [a[0] for a in accounts] == sorted(SEED_ADMINS)
    assert all(a[1] == "active" for a in accounts)
    assert roles == 3
    assert superadmins == [("sudheesh@invis.in",)]
    assert rep.counts["accounts_seeded"] == 3


def test_seeding_reactivates_an_existing_admin_without_duplicating():
    engine = make_db()
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO usr_accounts (email, status) VALUES ('saju@invis.in', 'suspended')"))
        ensure_admin_accounts(conn, {"saju@invis.in": "admin"}, Report())
        status = conn.execute(text("SELECT status FROM usr_accounts WHERE email = 'saju@invis.in'")).scalar()
        count = conn.execute(text("SELECT COUNT(*) FROM usr_accounts")).scalar()
    assert status == "active" and count == 1
