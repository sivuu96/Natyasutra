"""Give the staff in SEED_ADMINS (db/migrate_legacy.py) their accounts and roles, on a database that
is already loaded. The legacy load does the same at its start; this is for a role changed later,
such as anitha@invis.in becoming a superadmin (2026-12-06).

Adds a missing account or role and brings back a revoked one. It never takes a role away, so an
admin made a superadmin keeps the admin role too (a superadmin can do everything either way).
A second run changes nothing. One transaction.

Usage (from the src/ folder):
    DATABASE_URL=... python db/seed_admins.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent))
from migrate_legacy import SEED_ADMINS, Report, ensure_admin_accounts  # noqa: E402

ACTIVE_ROLES = ("SELECT COUNT(*) FROM usr_accounts a JOIN usr_account_roles r ON r.account_id = a.id "
                "WHERE r.role = :r AND r.revoked_at IS NULL AND a.status = 'active'")


def run(target_url: str) -> dict[str, int]:
    with create_engine(target_url).begin() as target:
        before = target.execute(text(ACTIVE_ROLES), {"r": "superadmin"}).scalar()
        rep = Report()
        ensure_admin_accounts(target, SEED_ADMINS, rep)
        after = target.execute(text(ACTIVE_ROLES), {"r": "superadmin"}).scalar()
    return {"accounts_created": rep.counts["accounts_seeded"], "superadmins_before": before,
            "superadmins_now": after}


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
