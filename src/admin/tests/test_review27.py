"""Review of 2026-12-15: the Sales summary shows where the period's money went, under the overview tiles:
what came off the top, the gurus' and artists' shares after TDS, the TDS kept, and NatyaSutra's share,
one bar per currency the sales were split in, adding up to the bar's total."""

from decimal import Decimal

from app import reports, sales
from tests.conftest import make_account
from tests.test_review14 import _class, _sell, _site_rates, boss, boss_client, heads  # noqa: F401
from tests.test_review26 import _free


def test_where_the_money_went_adds_up_and_leaves_out_free_sign_ups(db, refs, boss, heads, boss_client):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    _sell(db, boss, cls, "one@example.org")
    _sell(db, boss, cls, "two@example.org")
    _free(db, boss, cls, "free@example.org")
    make_account(db, "abroad@example.org", "customer")
    sales.record_offline_sale(db, boss, {"email": "abroad@example.org", "item_id": cls.id, "price_kind": "fresh",
                                         "currency": "USD", "amount": Decimal("20"), "reference": "PP1", "free": False})
    period, _ = reports.period_for("this_month")
    money = reports.money_split(db, period)
    rupees, dollars = money["bars"]
    assert (rupees["currency"], rupees["sales"], rupees["total"]) == ("INR", 2, Decimal("2000.00"))
    assert sum(p["amount"] for p in rupees["parts"]) == rupees["total"]
    parts = {p["label"]: p["amount"] for p in rupees["parts"]}
    # each 1000 as in test_review24: share 247.97 less 24.80 TDS
    assert parts["Gurus' and artists' shares, after TDS"] == Decimal("446.34")
    assert parts["TDS kept from their shares"] == Decimal("49.60")
    assert rupees["kept"] == parts["NatyaSutra's share"] and rupees["from_other"] is None
    assert dollars["currency"] == "USD" and dollars["total"] == Decimal("20.00")  # split in its own currency
    assert money["unsplit"]["count"] == 0   # the free sign-up is no unsplit sale
    page = boss_client.get("/insights/sales").text
    assert "Where the money went" in page
    assert "NatyaSutra&#39;s share" in page or "NatyaSutra's share" in page
    assert page.index("Where the money went") < page.index('aria-label="Sales summary"')  # above the tabs
