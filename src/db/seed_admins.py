"""Give the staff in SEED_ADMINS their accounts and roles: on a new database, and for a role changed
later, such as anitha@invis.in becoming a superadmin (2026-12-06). (The old-site load, in git under the
tag before-squash, did the same at its start.)

Adds a missing account or role and brings back a revoked one. It never takes a role away, so an
admin made a superadmin keeps the admin role too (a superadmin can do everything either way).
A second run changes nothing. One transaction.

Usage (from the src/ folder):
    DATABASE_URL=... python db/seed_admins.py
"""

from __future__ import annotations

import os
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

# Staff who sign in to the admin by emailed code. No one has a password.
SEED_ADMINS = {
    "sudheesh@invis.in": "admin",
    "anitha@invis.in": "superadmin",
    "saju@invis.in": "admin",
}

ACTIVE_ROLES = ("SELECT COUNT(*) FROM usr_accounts a JOIN usr_account_roles r ON r.account_id = a.id "
                "WHERE r.role = :r AND r.revoked_at IS NULL AND a.status = 'active'")


def ensure_admin_accounts(target: Connection, accounts: dict[str, str]) -> int:
    """Create or update staff accounts with the given role. Safe to run more than once. Returns how many
    accounts were created."""
    created = 0
    for email, role in accounts.items():
        email = email.strip().lower()
        account_id = target.execute(text("SELECT id FROM usr_accounts WHERE email = :e"), {"e": email}).scalar()
        if account_id is None:
            account_id = target.execute(text(
                "INSERT INTO usr_accounts (email, status, legacy_source) VALUES (:e, 'active', 'seed')"),
                {"e": email}).lastrowid
            created += 1
        else:
            target.execute(text("UPDATE usr_accounts SET status = 'active' WHERE id = :i"), {"i": account_id})
        has_role = target.execute(text("SELECT 1 FROM usr_account_roles WHERE account_id = :a AND role = :r"),
                                  {"a": account_id, "r": role}).first()
        if has_role is None:
            target.execute(text("INSERT INTO usr_account_roles (account_id, role) VALUES (:a, :r)"),
                           {"a": account_id, "r": role})
        else:
            target.execute(text("UPDATE usr_account_roles SET revoked_at = NULL WHERE account_id = :a AND role = :r"),
                           {"a": account_id, "r": role})
    return created


def run(target_url: str) -> dict[str, int]:
    with create_engine(target_url).begin() as target:
        before = target.execute(text(ACTIVE_ROLES), {"r": "superadmin"}).scalar()
        created = ensure_admin_accounts(target, SEED_ADMINS)
        after = target.execute(text(ACTIVE_ROLES), {"r": "superadmin"}).scalar()
    return {"accounts_created": created, "superadmins_before": before, "superadmins_now": after}


def main() -> int:
    target_url = os.environ.get("DATABASE_URL")
    if not target_url:
        print("Set DATABASE_URL", file=sys.stderr)
        return 2
    counts = run(target_url)  # totals only: the Actions log is public
    print("Done. " + ", ".join(f"{k}: {v}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
