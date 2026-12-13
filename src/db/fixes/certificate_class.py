"""One-off data change from the review of 2026-12-13: the class each old certificate was for.

A certificate is for a class, and the list now has a Class column (054). The old site kept only a purchase
number on each download, and it matches none of the customer's orders, so the class can't be read from it.
Where the customer bought just one class (a paid or refunded order, deleted classes included), the
certificate can only be for that class, and this fills it in. The other downloads stay without a class and
show "Not recorded". A second run finds nothing to do.

Usage (from the src/ folder):
    DATABASE_URL=... python db/fixes/certificate_class.py            # only says what it would do
    DATABASE_URL=... python db/fixes/certificate_class.py --apply    # does it
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "admin"))

from sqlalchemy import func, select, update  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import CertificateDownload, Collection, Order, OrderItem  # noqa: E402


def only_class(db) -> dict[int, int]:
    """{account id: the one class they bought}, for the customers with old certificates and no class on them."""
    waiting = select(CertificateDownload.account_id).where(CertificateDownload.item_id.is_(None),
                                                            CertificateDownload.legacy_id.is_not(None))
    rows = db.execute(
        select(Order.account_id, func.min(OrderItem.item_id))
        .join(OrderItem, OrderItem.order_id == Order.id)
        .join(Collection, Collection.item_id == OrderItem.item_id)
        .where(Collection.kind == "programme", Order.status.in_(("paid", "refunded")), Order.account_id.in_(waiting))
        .group_by(Order.account_id).having(func.count(func.distinct(OrderItem.item_id)) == 1)).all()
    return {account_id: item_id for account_id, item_id in rows}


def run(db, apply: bool) -> None:
    found = only_class(db)
    rows = db.execute(select(func.count()).select_from(CertificateDownload).where(
        CertificateDownload.item_id.is_(None), CertificateDownload.legacy_id.is_not(None))).scalar_one()
    filled = db.execute(select(func.count()).select_from(CertificateDownload).where(
        CertificateDownload.item_id.is_(None), CertificateDownload.legacy_id.is_not(None),
        CertificateDownload.account_id.in_(list(found) or [0]))).scalar_one()
    print(f"  Old downloads without a class: {rows}. The class can be told for {filled} "
          f"({len(found)} customers who bought one class); {rows - filled} stay Not recorded.")
    if not apply:
        print("(nothing is changed until --apply)")
        return
    for account_id, item_id in found.items():
        db.execute(update(CertificateDownload).where(CertificateDownload.account_id == account_id,
                                                     CertificateDownload.item_id.is_(None),
                                                     CertificateDownload.legacy_id.is_not(None))
                   .values(item_id=item_id))
    db.commit()
    print(f"Downloads given their class: {filled}")


def main() -> None:
    if not os.environ.get("DATABASE_URL"):
        sys.exit(__doc__)
    apply = "--apply" in sys.argv
    db = SessionLocal()
    print("Changing:" if apply else "Would change (run with --apply to do it):")
    run(db, apply)
    db.close()


if __name__ == "__main__":
    main()
