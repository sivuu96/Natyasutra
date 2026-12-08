"""The old site's business history in the admin (DDL 026): abandoned checkouts and their time limit,
a running balance for gurus, yearly payouts for a financial year, and the day a guru's shares count from."""

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import revenue, sales
from app.content import ValidationError
from app.main import app
from app.models import Contributor, Order, OrderStatusLog, Payout, PayoutLine, RevenueEntry
from tests.test_pages import csrf_from, sign_in


@pytest.fixture(autouse=True)
def fresh_client():
    import tests.test_pages as pages_module
    pages_module.client = TestClient(app)
    global client
    client = pages_module.client
    yield


def _order(db, world, number: str, status: str, hours_ago: float = 0) -> Order:
    when = datetime.utcnow() - timedelta(hours=hours_ago)
    order = Order(account_id=world["customer"].id, order_number=number, status=status, currency="INR",
                  subtotal_inr=Decimal("1500"), discount_inr=0, tax_inr=0, total_inr=Decimal("1500"), refunded_inr=0,
                  created_at=when, updated_at=when)
    db.add(order)
    db.commit()
    return order


# ---------- unpaid checkouts ----------

def test_the_orders_list_shows_paid_and_refunded_unless_asked(db, world):
    _order(db, world, "OLD-ABANDONED", "abandoned", 500)
    _order(db, world, "OLD-FAILED", "failed", 500)
    sign_in("sudheesh@invis.in")
    default = client.get("/orders").text
    assert world["order"].order_number in default
    assert "OLD-ABANDONED" not in default and "OLD-FAILED" not in default
    every = client.get("/orders?status=any").text
    assert "OLD-ABANDONED" in every and "OLD-FAILED" in every
    assert "OLD-ABANDONED" in client.get("/orders?status=unpaid").text
    assert "Abandoned checkout" in client.get("/orders?status=abandoned").text
    # an order number is found whatever its status
    assert "OLD-FAILED" in client.get("/orders?q=OLD-FAILED").text


def test_checkouts_past_the_limit_are_closed_as_abandoned(db, world):
    old = _order(db, world, "WEB-OLD", "at_gateway", 30)
    fresh = _order(db, world, "WEB-NEW", "initiated", 1)
    assert sales.checkout_hours(db) == 24
    assert [o.id for o in db.execute(sales.stale_checkouts(db)).scalars()] == [old.id]
    assert sales.close_stale_checkouts(db, world["admin"]) == 1
    db.refresh(old)
    db.refresh(fresh)
    assert old.status == "abandoned" and fresh.status == "initiated"
    log = db.execute(select(OrderStatusLog).where(OrderStatusLog.order_id == old.id)).scalars().one()
    assert (log.from_status, log.to_status) == ("at_gateway", "abandoned")
    assert db.get(Order, world["order"].id).status == "paid"


def test_the_time_limit_is_a_setting(db, world):
    with pytest.raises(ValidationError):
        sales.set_checkout_hours(db, world["boss"], 0)
    with pytest.raises(ValidationError):
        sales.set_checkout_hours(db, world["boss"], None)
    _order(db, world, "WEB-3H", "at_gateway", 3)
    sign_in("sudheesh@invis.in")
    token = csrf_from(client.get("/settings/lists").text)
    client.post("/settings/checkout-hours", data={"csrf_token": token, "hours": "2"})
    assert sales.checkout_hours(db) == 2
    page = client.get("/orders").text
    assert "Close them as abandoned" in page
    token = csrf_from(page)
    client.post("/orders/close-abandoned", data={"csrf_token": token})
    assert db.execute(select(Order.status).where(Order.order_number == "WEB-3H")).scalar_one() == "abandoned"


# ---------- what a guru is owed ----------

def _owed(db, world) -> dict:
    return next(b for b in revenue.balances(db) if b["contributor_id"] == world["guru"])


def test_the_balance_is_earned_less_payouts_not_matched_sales(db, world):
    """An old-site payment paid more than the sales it could be matched to: the balance counts the payment."""
    revenue.cancel(db, world["boss"], world["payout"], "Redo")
    assert _owed(db, world)["owed"] == Decimal("664.20")
    db.add(Payout(contributor_id=world["guru"], kind="sales_share", amount=Decimal("500.00"), currency="INR",
                  status="paid", requested_by=world["boss"].id, legacy_id=7, created_at=datetime.utcnow()))
    db.commit()
    balance = _owed(db, world)
    assert balance["paid"] == Decimal("500.00") and balance["owed"] == Decimal("164.20")


def test_fees_are_not_taken_from_the_share_of_sales(db, world):
    fee = Payout(contributor_id=world["guru"], kind="workshop_fee", amount=Decimal("10000"), currency="INR",
                 status="paid", requested_by=world["boss"].id, created_at=datetime.utcnow())
    db.add(fee)
    db.flush()
    db.add(PayoutLine(payout_id=fee.id, revenue_line_id=None, amount=Decimal("10000")))
    db.commit()
    balance = _owed(db, world)
    assert balance["paid"] == 0 and balance["waiting"] == Decimal("664.20")
    sign_in("sudheesh@invis.in")
    assert "Workshop fee" in client.get("/payouts?status=").text


def test_shares_before_the_shares_from_day_are_not_owed(db, world):
    revenue.cancel(db, world["boss"], world["payout"], "Redo")
    person = db.get(Contributor, world["guru"])
    revenue.set_shares_from(db, world["boss"], person, date.today() + timedelta(days=1))
    assert next((b for b in revenue.balances(db) if b["contributor_id"] == world["guru"]), None) is None
    assert revenue.unpaid_shares(db, world["guru"], "INR") == []
    revenue.set_shares_from(db, world["boss"], person, None)
    assert _owed(db, world)["owed"] == Decimal("664.20")


def test_shares_from_is_set_on_the_bank_tab(db, world):
    sign_in("sudheesh@invis.in")
    page = client.get(f"/people/{world['guru']}?tab=bank").text
    assert "Shares count from" in page
    client.post(f"/people/{world['guru']}/shares-from",
                data={"csrf_token": csrf_from(page), "shares_from": "2022-04-01"})
    db.expire_all()
    assert db.get(Contributor, world["guru"]).shares_from == date(2022, 4, 1)


# ---------- yearly payouts ----------

def test_financial_years_run_april_to_march():
    assert revenue.fy_start(date(2024, 4, 1)) == 2024
    assert revenue.fy_start(date(2025, 3, 31)) == 2024
    assert revenue.fy_range(2024) == (date(2024, 4, 1), date(2025, 3, 31))
    assert revenue.fy_label(2024) == "2024–25"


def test_a_payout_for_a_financial_year_pays_that_years_sales(db, world):
    revenue.cancel(db, world["boss"], world["payout"], "Redo")
    entry = db.execute(select(RevenueEntry)).scalars().first()
    entry.created_at = datetime(2024, 6, 1)
    db.commit()
    assert [y for y, _ in revenue.unpaid_years(db, world["guru"], "INR")] == [2024]
    with pytest.raises(ValidationError):
        line_ids = [s["line"].id for s in revenue.unpaid_shares(db, world["guru"], "INR")]
        revenue.request_payout(db, world["admin"], world["guru"], "INR", line_ids, None, 2025)
    db.rollback()
    shares = revenue.unpaid_shares(db, world["guru"], "INR", 2024)
    payout = revenue.request_payout(db, world["admin"], world["guru"], "INR", [s["line"].id for s in shares], None, 2024)
    assert (payout.period_from, payout.period_to) == (date(2024, 4, 1), date(2025, 3, 31))
    sign_in("sudheesh@invis.in")
    assert "Financial year 2024–25" not in client.get(f"/payouts/new?person={world['guru']}").text  # all paid now
    assert "sales from 01 Apr 2024 to 31 Mar 2025" in client.get(f"/payouts/{payout.id}").text


# ---------- the split, as the old site worked it out ----------

def test_off_the_top_heads_come_off_one_after_another():
    """The old site's own example: a ₹6,000 sale of Devi Stuti (gateway 5.5%, GST 18%, marketing 20%,
    guru 40% with 10% TDS, admin 60%) gave 330, 1,021, 930, guru 1,339 after TDS, TDS 149, admin 2,231."""
    from types import SimpleNamespace as N
    head = lambda code, stage, payee=False: N(code=code, title=code, stage=stage, is_payee_line=payee)  # noqa: E731
    line = lambda pct, who=None: N(percent=Decimal(pct), contributor_id=who)  # noqa: E731
    lines = [(line("5.5"), head("gateway", "off_the_top"), None), (line("18"), head("gst", "off_the_top"), None),
             (line("20"), head("marketing", "off_the_top"), None), (line("40", 7), head("guru", "share", True), None),
             (line("60"), head("admin", "share"), None), (line("10", 7), head("tds", "from_share"), None)]
    got = {p["head"].code: p["amount"] for p in revenue.split(Decimal("6000"), lines)}
    assert got["gateway"] == Decimal("330.00") and got["gst"] == Decimal("1020.60")
    assert got["marketing"] == Decimal("929.88") and got["admin"] == Decimal("2231.71")
    assert got["guru"] - got["tds"] == Decimal("1339.03")  # the old site, in whole rupees: 1,339
    assert revenue.check_rule([(line("122"), head("x", "off_the_top"), None)])  # nothing left to share
