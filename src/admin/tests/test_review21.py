"""Thirteenth review (2026-12-12): artists' old keywords as tags, one person's earnings, a Bought filter,
totals on the customer and order lists, and five order statuses."""

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import select, text

from app import people, sales
from app.content import ValidationError
from app.fmt import ORDER_STATUS
from app.models import Contributor, Order, OrderStatusLog
from tests.conftest import make_account, make_class
from tests.test_review18 import _sale
from tests.test_review3 import admin, client  # noqa: F401


def _fix():
    path = Path(__file__).resolve().parents[2] / "db" / "fixes" / "artist_keywords.py"
    spec = importlib.util.spec_from_file_location("artist_keywords", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_old_keywords_become_artist_tags_and_a_merged_record_adds_its_own(db, refs, admin):
    fix = _fix()
    for column in ("legacy_table VARCHAR(40)", "legacy_id INTEGER"):  # kept by the DDL, not the model
        db.execute(text(f"ALTER TABLE usr_contributors ADD COLUMN {column}"))
    guru = Contributor(contributor_type="guru", display_name="Dr Rajashree Warrier", status="active")
    twin = Contributor(contributor_type="artist", display_name="Dr. Rajashree Warrier", status="active")
    db.add_all([guru, twin])
    db.flush()
    twin.merged_into_id = guru.id
    db.execute(text("UPDATE usr_contributors SET legacy_table='tb_guru_basics', legacy_id=18 WHERE id=:i"), {"i": guru.id})
    db.execute(text("UPDATE usr_contributors SET legacy_table='tb_music_artist', legacy_id=7 WHERE id=:i"), {"i": twin.id})
    db.commit()
    people.set_contributor_tags(db, guru, "Already typed")
    db.commit()
    rows = [{"legacy_table": "tb_guru_basics", "legacy_id": "18", "keywords": "Rajashree Warrier,  dance, Bharatanatyam"},
            {"legacy_table": "tb_music_artist", "legacy_id": "7", "keywords": "Rajashree Warrier, classical music"},
            {"legacy_table": "tb_guru_basics", "legacy_id": "99", "keywords": "Nobody here"}]
    assert fix.add_keywords(db, admin, apply=True, rows=rows) == 1
    assert set(people.contributor_tags(db, guru.id).split(", ")) == {
        "Already typed", "Bharatanatyam", "classical music", "dance", "Rajashree Warrier"}
    assert fix.add_keywords(db, admin, apply=False, rows=rows) == 0


def test_see_their_earnings_shows_only_that_person_and_leads_back_to_them(db, refs, admin, client):
    guru = Contributor(contributor_type="guru", display_name="Guru Pali", status="active")
    db.add(guru)
    db.commit()
    page = client.get(f"/revenue/person/{guru.id}").text
    assert "Guru Pali: earnings" in page and f'href="/people/{guru.id}?tab=work"' in page
    assert "Paid sales with no split" not in page and "Everyone's revenue" in page
    assert "Guru Pali: earnings" not in client.get("/revenue").text


def test_bought_is_the_other_side_of_never_bought_and_lists_show_their_totals(db, refs, admin, client):
    cls = make_class(db, admin, "Bharatanatyam")
    buyer, refunded, never = (make_account(db, f"{n}@example.com", "customer") for n in ("buyer", "refunded", "never"))
    _sale(db, buyer, cls, "B-1")
    _sale(db, refunded, cls, "B-2", status="refunded")
    _sale(db, never, cls, "B-3", status="abandoned")
    names = {"buyer", "refunded", "never"}

    def shown(buying):
        return {a.email.split("@")[0] for a, _ in db.execute(people.customers_query(buying=buying)).all()} & names
    assert shown("bought") == {"buyer", "refunded"} and shown("never") == {"never"}
    assert shown("bought") | shown("never") == names
    assert "Bought something" in client.get("/customers").text
    assert '<h1>Customers <span class="count">3</span></h1>' in client.get("/customers").text
    assert '<h1>Orders <span class="count">3</span></h1>' in client.get("/orders").text  # All, the default (2026-12-13)
    assert '<h1>Orders <span class="count">1</span></h1>' in client.get("/orders?status=paid").text


def test_orders_have_five_statuses_and_closing_one_makes_it_not_paid(db, refs, admin, client):
    assert list(ORDER_STATUS) == ["initiated", "paid", "refunded", "failed", "abandoned"]
    assert ORDER_STATUS["initiated"] == ORDER_STATUS["abandoned"] == "Unpaid"  # one unpaid kind (2026-12-13)
    cls = make_class(db, admin, "Odissi")
    customer = make_account(db, "late@example.com", "customer")
    waiting = _sale(db, customer, cls, "W-1", status="initiated")
    paid = _sale(db, customer, cls, "W-2")
    closed = _sale(db, customer, cls, "W-3", status="abandoned")
    with pytest.raises(ValidationError):
        sales.cancel(db, paid, admin)
    with pytest.raises(ValidationError):
        sales.cancel(db, closed, admin)  # already not paid
    page = client.get(f"/orders/{waiting.id}").text
    assert "Close as not paid" in page and "Unpaid" in page
    sales.cancel(db, waiting, admin)
    assert db.get(Order, waiting.id).status == "abandoned"
    log = db.execute(select(OrderStatusLog).where(OrderStatusLog.order_id == waiting.id)).scalar_one()
    assert (log.to_status, log.actor_id) == ("abandoned", admin.id)
    db.add(OrderStatusLog(order_id=paid.id, from_status="at_gateway", to_status="paid"))  # an old step
    db.commit()
    assert "At the payment page" in client.get(f"/orders/{paid.id}").text
    listing = client.get("/orders").text
    assert "Started, not paid" not in listing and "Cancelled" not in listing
    assert "Any not paid" not in listing
