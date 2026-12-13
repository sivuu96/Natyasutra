"""One-off data change from the review of 2026-12-13: a pack of parts takes its class's place in discounts.

When Intermediate Lessons was sold as its two parts (12 Dec 2026), only its discounts that had not ended moved
to the pack. Its two ended coupons (INTR23 and INTR07) stayed on the removed class, so a coupon's "What it
covers" named a class no longer on sale. The review asked for a clean substitution: every discount covering
the class covers the pack instead, and a customer rule "has (not) bought" the class names the pack, as "Sell
as parts" now does (app/bundles.substitute_discounts). The orders those coupons were used on keep their own
lines, so the sales history doesn't change.

Each class's history gets a note under the account given. A second run finds nothing to do.

Usage (from the src/ folder):
    DATABASE_URL=... python db/fixes/pack_discounts.py anitha@invis.in            # only says what it would do
    DATABASE_URL=... python db/fixes/pack_discounts.py anitha@invis.in --apply    # does it
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "admin"))
sys.path.insert(0, str(HERE))

from sqlalchemy import select  # noqa: E402

from app import bundles  # noqa: E402
from app.content import log_change  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Account, DiscountAudience, DiscountCode, DiscountItem  # noqa: E402
from pack_access import switches  # noqa: E402


def run(db, actor: Account, apply: bool) -> None:
    done = 0
    for whole, pack, _, _ in switches(db):
        ids = set(db.execute(select(DiscountItem.discount_id).where(DiscountItem.item_id == whole.id)).scalars())
        ids |= set(db.execute(select(DiscountAudience.discount_id).where(DiscountAudience.item_id == whole.id)).scalars())
        if not ids:
            continue
        codes = sorted(db.execute(select(DiscountCode.code).where(DiscountCode.discount_id.in_(ids))).scalars())
        print(f"  {whole.title} (#{whole.id}) -> pack #{pack.id}: {len(ids)} discounts move to the pack "
              f"({', '.join(codes) or 'no codes'})")
        if not apply:
            continue
        moved = bundles.substitute_discounts(db, whole.id, pack.id)
        log_change(db, whole, actor, {"discounts": (f"{moved} on this class", f"moved to the pack #{pack.id}")})
        db.commit()
        done += 1
    print(f"Classes whose discounts moved to their pack: {done}" if apply else "(nothing is changed until --apply)")


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apply = "--apply" in sys.argv
    if len(args) != 1 or not os.environ.get("DATABASE_URL"):
        sys.exit(__doc__)
    db = SessionLocal()
    actor = db.execute(select(Account).where(Account.email == args[0].strip().lower())).scalar_one_or_none()
    if actor is None:
        sys.exit(f"No account {args[0]}.")
    print("Changing:" if apply else "Would change (run with --apply to do it):")
    run(db, actor, apply)
    db.close()


if __name__ == "__main__":
    main()
