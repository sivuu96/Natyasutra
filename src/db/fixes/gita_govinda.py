"""One-off data changes for Gita Govinda and the old removed dance classes (decided 2026-12-12).

Gita Govinda now has 6 live classes (and Sritha Kamala, Not live). Its other song classes were taken off
the old site and their buyers refunded there, which the old site's data did not record.

1. Refunds: the two orders that bought all 24 songs ($360 each, June and August 2023) were refunded on
   28 Apr 2025. They are recorded as full refunds dated then, with their access taken away. Their revenue
   is reversed; none of it was paid out.
2. Access for 1 year: every access to a removed dance class and to a Gita Govinda class is cut to one year
   from its start (the old site gave some until 1 Sep 2028). Access whose year has passed is ended.
3. The removed dance classes from the old site (the 63 song classes and Neela Varnam) are deleted: they
   leave the admin's lists and search. Their orders, refunds, access history and reviews stay, and an order
   still shows the class's name.

Each change goes through the admin's own code or its history log, under the account given. A second run
finds nothing to do.

Usage (from the src/ folder):
    DATABASE_URL=... python db/fixes/gita_govinda.py anitha@invis.in            # only says what it would do
    DATABASE_URL=... python db/fixes/gita_govinda.py anitha@invis.in --apply    # does it
"""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "admin"))

from sqlalchemy import select, text  # noqa: E402

from app import sales  # noqa: E402
from app.content import log_change  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    Account, Collection, DimClassArea, Entitlement, Item, Membership, Order, OrderStatusLog, Refund,
)
from app.web import audit  # noqa: E402

REFUNDED_ORDERS = ("145673a6b74a47dac61d", "928202aad01e4c0c0ab8")  # all 24 songs, $360 each
REFUND_DATE = datetime(2025, 4, 28)
REFUND_REASON = "Refunded on the old site: the Gita Govinda song classes were taken off the site."
GITA_GOVINDA = "Gita Govinda"


def one_year_after(start: datetime) -> datetime:
    try:
        return start.replace(year=start.year + 1)
    except ValueError:  # 29 February
        return start.replace(year=start.year + 1, day=28)


def removed_classes(db) -> list[Item]:
    dance = db.execute(select(DimClassArea.id).where(DimClassArea.code == "dance")).scalar()
    return list(db.execute(select(Item).join(Collection, Collection.item_id == Item.id).where(
        Collection.kind == "programme", Collection.area_id == dance, Item.status == "archived",
        Item.deleted_at.is_(None),
        # from the old site, and removed there: not removed in this admin (such as a class sold as parts)
        Item.id.in_(text("SELECT id FROM cnt_item WHERE legacy_id IS NOT NULL")),
        Item.id.not_in(text("(SELECT item_id FROM log_content_changes WHERE action = 'archive')")))
        .order_by(Item.title, Item.id)).scalars())


def gita_govinda_classes(db) -> list[int]:
    collection = db.execute(select(Item.id).join(Collection, Collection.item_id == Item.id).where(
        Collection.kind == "collection", Item.title == GITA_GOVINDA, Item.deleted_at.is_(None))).scalar()
    return list(db.execute(select(Membership.item_id).where(Membership.collection_item_id == collection)).scalars()) \
        if collection else []


def refunds(db, actor, apply: bool) -> int:
    orders = [o for o in db.execute(select(Order).where(Order.order_number.in_(REFUNDED_ORDERS))).scalars()
              if o.status == "paid"]
    for order in orders:
        print(f"  order {order.order_number} (customer {order.account_id}, {order.created_at:%d %b %Y}): "
              f"{order.currency} {sales.order_total(order)} -> refunded on {REFUND_DATE:%d %b %Y}, access taken away")
        if apply:
            sales.refund(db, order, actor, None, take_access=True, reason=REFUND_REASON)
            for row in db.execute(select(Refund).where(Refund.order_id == order.id)).scalars():
                row.created_at = REFUND_DATE
            for row in db.execute(select(OrderStatusLog).where(OrderStatusLog.order_id == order.id,
                                                               OrderStatusLog.to_status == "refunded")).scalars():
                row.created_at = REFUND_DATE
            db.commit()
    return len(orders)


def one_year_access(db, actor, apply: bool, item_ids: list[int]) -> int:
    now = datetime.utcnow()
    rows = [e for e in db.execute(select(Entitlement).where(Entitlement.item_id.in_(item_ids or [0]))).scalars()
            if e.access_end is None or e.access_end > one_year_after(e.access_start)]
    for e in rows:
        end = one_year_after(e.access_start)
        ended = e.status == "active" and end <= now
        until = f"{e.access_end:%d %b %Y}" if e.access_end else "for life"
        print(f"  access {e.id} (customer {e.account_id}, class {e.item_id}, {e.status}): "
              f"{e.access_start:%d %b %Y} to {until} -> to {end:%d %b %Y}" + (", ended" if ended else ""))
        if apply:
            audit(db, actor, "access.one_year", "entitlement", e.id,
                  before={"access_end": e.access_end, "status": e.status},
                  after={"access_end": end, "status": "expired" if ended else e.status})
            e.access_end = end
            if ended:
                e.status = "expired"
    if apply:
        db.commit()
    return len(rows)


def delete_classes(db, actor, apply: bool, classes: list[Item]) -> int:
    for item in classes:
        print(f"  class {item.id} {item.title}")
        if apply:
            log_change(db, item, actor, {"deleted": (None, "yes")}, action="delete")
            item.deleted_at = datetime.utcnow()
    if apply:
        db.commit()
    return len(classes)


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
    classes = removed_classes(db)
    print(f"Orders recorded as refunded: {refunds(db, actor, apply)}")
    ids = sorted({c.id for c in classes} | set(gita_govinda_classes(db)))
    print(f"Access cut to one year: {one_year_access(db, actor, apply, ids)}")
    print(f"Removed classes deleted: {delete_classes(db, actor, apply, classes)}")
    db.close()


if __name__ == "__main__":
    main()
