"""Gita Govinda and the old removed dance classes (2026-12-12): the two all-songs orders recorded as refunded on
28 Apr 2025, access to these classes cut to one year, and the removed classes deleted with their order
history kept."""

import importlib.util
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select, text

from app import sales
from app.models import (
    Collection, ContentChange, Entitlement, Item, Membership, Order, OrderItem, OrderStatusLog, Refund,
)
from tests.conftest import make_account, make_class, make_collection
from tests.test_review3 import admin, client  # noqa: F401


def _fix():
    path = Path(__file__).resolve().parents[2] / "db" / "fixes" / "gita_govinda.py"
    spec = importlib.util.spec_from_file_location("gita_govinda", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _old_class(db, admin, refs, title, status="archived"):
    cls = make_class(db, admin, title)
    db.get(Collection, cls.id).area_id = refs["dance"]
    db.get(Item, cls.id).status = status
    db.commit()
    db.execute(text("UPDATE cnt_item SET legacy_id = :n WHERE id = :id"), {"n": 900000 + cls.id, "id": cls.id})
    db.commit()
    return cls


def _order(db, account, number, cls, when):
    order = Order(account_id=account.id, order_number=number, status="paid", currency="USD",
                  subtotal_inr=Decimal("0"), subtotal_usd=Decimal("360"), discount_inr=0, tax_inr=0,
                  total_inr=Decimal("0"), total_usd=Decimal("360"), refunded_inr=0, created_at=when, updated_at=when)
    db.add(order)
    db.flush()
    line = OrderItem(order_id=order.id, item_id=cls.id, unit_price_inr=0, line_total_inr=0, tax_inr=0)
    db.add(line)
    db.flush()
    db.add(Entitlement(account_id=account.id, item_id=cls.id, order_item_id=line.id, access_start=when,
                       access_end=datetime(2028, 9, 1), status="active"))
    db.commit()
    return order


def test_removed_classes_are_refunded_cut_to_a_year_and_deleted_with_their_orders_kept(db, refs, admin, client):
    fix = _fix()
    db.execute(text("ALTER TABLE cnt_item ADD COLUMN legacy_id INTEGER"))  # kept by the DDL, not the model
    db.commit()
    song = _old_class(db, admin, refs, "Kuru Yadu Nandana")
    kept = _old_class(db, admin, refs, "Sritha Kamala", status="draft")       # not removed: stays
    live = _old_class(db, admin, refs, "Dheera Sameere", status="published")  # live Gita Govinda class
    split = make_class(db, admin, "Sold As Parts")                            # archived in this admin: stays
    db.get(Collection, split.id).area_id = refs["dance"]
    db.get(Item, split.id).status = "archived"
    db.commit()
    db.execute(text("UPDATE cnt_item SET legacy_id = 1 WHERE id = :id"), {"id": split.id})
    db.add(ContentChange(item_id=split.id, actor_account_id=admin.id, action="archive"))
    db.commit()
    gita = make_collection(db, admin, "collection", "Gita Govinda")
    db.add_all([Membership(collection_item_id=gita.id, item_id=kept.id, display_order=1),
                Membership(collection_item_id=gita.id, item_id=live.id, display_order=2)])
    db.commit()

    buyer = make_account(db, "songs@example.com", None)
    other = make_account(db, "live@example.com", None)
    order = _order(db, buyer, fix.REFUNDED_ORDERS[0], song, datetime(2023, 6, 27))
    recent = datetime.utcnow() - timedelta(days=30)
    _order(db, other, "live-buyer-0001", live, recent)

    assert [c.id for c in fix.removed_classes(db)] == [song.id]
    assert fix.refunds(db, admin, apply=True) == 1
    ids = sorted({song.id} | set(fix.gita_govinda_classes(db)))
    assert fix.one_year_access(db, admin, apply=True, item_ids=ids) == 2
    assert fix.delete_classes(db, admin, apply=True, classes=fix.removed_classes(db)) == 1
    db.expire_all()

    order = db.get(Order, order.id)
    assert order.status == "refunded" and sales.order_refunded(order) == Decimal("360")
    refund = db.execute(select(Refund).where(Refund.order_id == order.id)).scalar_one()
    assert refund.created_at == datetime(2025, 4, 28) and refund.took_access
    logged = db.execute(select(OrderStatusLog).where(OrderStatusLog.order_id == order.id,
                                                     OrderStatusLog.to_status == "refunded")).scalar_one()
    assert logged.created_at == datetime(2025, 4, 28)

    songs = db.execute(select(Entitlement).where(Entitlement.item_id == song.id)).scalar_one()
    assert songs.access_end == datetime(2024, 6, 27) and songs.status != "active"
    fresh = db.execute(select(Entitlement).where(Entitlement.item_id == live.id)).scalar_one()
    assert fresh.access_end.date() == (recent.replace(year=recent.year + 1)).date() and fresh.status == "active"

    assert db.get(Item, song.id).deleted_at is not None
    for still in (kept, live, split):
        assert db.get(Item, still.id).deleted_at is None
    page = client.get(f"/orders/{order.id}")
    assert page.status_code == 200 and "Kuru Yadu Nandana" in page.text and "(deleted)" in page.text
    assert f'href="/items/{song.id}"' not in page.text

    # a second run finds nothing to do
    assert fix.refunds(db, admin, apply=False) == 0
    assert fix.one_year_access(db, admin, apply=False, item_ids=ids) == 0
    assert fix.removed_classes(db) == []
