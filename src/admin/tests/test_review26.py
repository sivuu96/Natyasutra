"""Review of 2026-12-13 (fourth round): free sign-ups kept apart from sales. A completed order that came to
nothing (a free workshop, a free place) is Free: its own Orders tab, out of the sales figures with its own
tile and list, not a buyer on Customers, its own switch on a class's Sales tab, nothing to split or refund."""

from decimal import Decimal

import pytest
from sqlalchemy import select

from app import people, reports, revenue, sales
from app.content import ValidationError
from app.models import Order, OrderItem, RevenueEntry
from tests.conftest import make_account
from tests.test_review14 import _class, _sell, _site_rates, boss, boss_client, heads  # noqa: F401


def _free(db, boss, cls, email):
    make_account(db, email, "customer")
    return sales.record_offline_sale(db, boss, {"email": email, "item_id": cls.id, "price_kind": "fresh",
                                                "currency": "INR", "amount": None, "reference": None, "free": True})


@pytest.fixture
def mixed(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    workshop = _class(db, boss, refs, "Dance As An Education", teacher=refs["guru"])
    paid_class = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    _sell(db, boss, paid_class, "payer@example.org")
    free1 = _free(db, boss, workshop, "free1@example.org")
    _free(db, boss, workshop, "free2@example.org")
    return {"workshop": workshop, "paid_class": paid_class, "free_order": free1}


def test_free_orders_have_their_own_tab_and_read_free(db, mixed, boss_client):
    def shown(status):
        return {o.order_number for o, _ in db.execute(sales.orders_query(status=status)).all()}
    free_numbers = shown("free")
    assert len(free_numbers) == 2 and mixed["free_order"].order_number in free_numbers
    assert not free_numbers & shown("paid") and len(shown("paid")) == 1
    assert len(shown("")) == 3   # All has everything
    page = boss_client.get("/orders").text
    assert ">Free <span" in page and "Free means a completed order that came to nothing" in page
    detail = boss_client.get(f"/orders/{mixed['free_order'].id}").text
    assert '<p class="lead">Free ·' in detail and "<h2>Refund</h2>" not in detail


def test_a_free_order_has_nothing_to_refund_or_split(db, boss, mixed):
    with pytest.raises(ValidationError, match="nothing to refund"):
        sales.refund(db, mixed["free_order"], boss, None, False, "test")
    lines = select(OrderItem.id).where(OrderItem.order_id == mixed["free_order"].id)
    assert db.execute(select(RevenueEntry).where(RevenueEntry.order_item_id.in_(lines))).first() is None
    assert all(o.id != mixed["free_order"].id for _, o, _ in revenue.sales_without_revenue(db))


def test_the_sales_summary_counts_paid_orders_and_free_sign_ups_apart(db, mixed, boss_client):
    period, _ = reports.period_for("this_month")
    head = reports.headline(db, period)
    assert (head["orders"], head["items"], head["free"], head["free_people"]) == (1, 1, 2, 2)
    areas, items = reports.by_area_and_item(db, period)
    assert [r["item"].title for r in items] == ["Kathak Basics"]
    free = reports.free_items(db, period)
    assert [(r["item"].title, r["signups"]) for r in free] == [("Dance As An Education", 2)]
    page = boss_client.get("/insights/sales").text
    assert "Free sign-ups</span>" in page and 'id="free-signups"' in page
    gurus = {g["person"].id: g for g in reports.gurus(db, period)}
    assert gurus[db.execute(select(revenue.Contributor.id)).scalars().first()]["sales"] == 1
    text = boss_client.get("/insights/sales.csv?period=this_month").text
    assert ",free,INR,Dance As An Education," in text


def test_customers_who_only_signed_up_free_have_their_own_filter(db, mixed):
    def emails(buying):
        return {a.email for a, _ in db.execute(people.customers_query(buying=buying)).all()}
    assert emails("bought") == {"payer@example.org"}
    assert emails("free_only") == {"free1@example.org", "free2@example.org"}
    assert not emails("never") & (emails("bought") | emails("free_only"))
    ids = {a.id: a.email for a, _ in db.execute(people.customers_query()).all()}
    counts = people.order_counts(db, list(ids))
    assert {ids[i]: n for i, n in counts.items()} == {"payer@example.org": 1}


def test_a_workshops_sales_tab_shows_free_sign_ups_apart(db, mixed, boss_client):
    url = f"/classes/{mixed['workshop'].id}?tab=sales"
    only_free = boss_client.get(url).text   # no paid sales: it opens on the free sign-ups
    assert "2 free sign-ups" in only_free and "free1@example.org" in only_free
    paid = boss_client.get(url + "&kind=paid").text
    assert "0 sold" in paid and "free1@example.org" not in paid and "Free sign-ups <span" in paid
    other = boss_client.get(f"/classes/{mixed['paid_class'].id}?tab=sales").text
    assert "1 sold" in other and "Free sign-ups <span" not in other  # no switch when nothing was free


def test_opening_an_item_by_number_keeps_the_tab_asked_for(db, mixed, boss_client):
    response = boss_client.get(f"/items/{mixed['workshop'].id}?tab=sales&kind=free", follow_redirects=False)
    assert response.headers["location"] == f"/classes/{mixed['workshop'].id}?tab=sales&kind=free"
