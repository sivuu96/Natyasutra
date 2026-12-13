"""Review of 2026-12-13 (second round): coupons known by their code with classes ticked on the new form, every
class in the list; orders as All, Paid, Unpaid, Refunded, Payment failed; a person's earnings as a wheel;
an exception for several classes at once; payments recorded, not requested; no Hidden reviews; one row per
certificate, with its class."""

import importlib.util
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from app import bundles, community, items, revenue, sales
from app.content import ValidationError
from app.models import (
    CertificateDownload, ContentChange, Discount, DiscountCode, DiscountItem, Item, Payout, RatingReview,
    SplitRule, SplitRuleItem,
)
from tests.conftest import make_account
from tests.test_review14 import _class, _person, _sell, _site_rates, boss, boss_client, heads  # noqa: F401
from tests.test_review16 import course  # noqa: F401


def _fix(name):
    path = Path(__file__).resolve().parents[2] / "db" / "fixes" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------- coupons ----------

def _discount_form(client, **extra):
    token = client.token(client.get("/discounts/new").text)
    return {"csrf_token": token, "effect_type": "percent_off", "value_percent": "10", "status": "active",
            "stacking": "alone", "item_scope": "listed_items", "applies_to_price_kind": "fresh", "priority": "100",
            "max_per_order": "1", **extra}


def test_a_coupon_has_no_team_name_and_its_classes_are_ticked_when_it_is_made(db, refs, boss, course, boss_client):
    page = boss_client.get("/discounts/new").text
    assert "Name for the team" not in page and 'name="name"' not in page
    assert "Part I - Intermediate Lessons" in page and "Find in the list" in page  # ticked on the new form
    form = _discount_form(boss_client, code="parts10")
    response = boss_client.post("/discounts/new", data={**form, "item_id": [str(course["p1"].id), str(course["p2"].id)]},
                                follow_redirects=False)
    discount = db.execute(select(Discount).join(DiscountCode).where(DiscountCode.code == "PARTS10")).scalar_one()
    assert response.headers["location"] == f"/discounts/{discount.id}"
    assert discount.name == "PARTS10"  # the stored name follows the code
    covered = set(db.execute(select(DiscountItem.item_id).where(DiscountItem.discount_id == discount.id)).scalars())
    assert covered == {course["p1"].id, course["p2"].id}
    listing = boss_client.get("/discounts").text
    assert "<th>Code</th>" in listing and "<strong>PARTS10</strong>" in listing
    assert "PARTS10" in boss_client.get("/discounts?q=parts").text  # found by its code
    # with no code it needs a name customers see
    form = _discount_form(boss_client)
    after = boss_client.post("/discounts/new", data=form, follow_redirects=True).text
    assert "a coupon code, or a name customers see" in after


def test_the_coupon_list_has_every_class_and_not_a_removed_one(db, refs, boss, course, boss_client):
    for n in range(70):  # more than the old cut-off of 60, all before "Part I" from A to Z
        _class(db, boss, refs, f"A class {n:02d}")
    bundle, _ = bundles.sell_as_parts(db, boss, course["whole"], [course["p1"].id, course["p2"].id])
    groups = dict(items.sellable_groups(db))
    classes = {i.id for i in groups["Classes"]}
    assert course["p1"].id in classes and course["p2"].id in classes
    assert course["whole"].id not in classes  # removed: the pack has its name now
    assert [i.id for i in groups["Bundles of classes"]] == [bundle.id]
    page = boss_client.get("/discounts/new").text
    assert page.count(">Intermediate Lessons<") == 1
    assert "Bundles of classes" in page
    # adding several at once on a coupon's page
    discount = Discount(name="X", status="active", valid_from=datetime(2026, 1, 1), value_percent=10)
    db.add(discount)
    db.commit()
    token = boss_client.token(boss_client.get(f"/discounts/{discount.id}").text)
    boss_client.post(f"/discounts/{discount.id}/items/add",
                     data={"csrf_token": token, "item_id": [str(course["p1"].id), str(bundle.id)]})
    assert set(db.execute(select(DiscountItem.item_id).where(DiscountItem.discount_id == discount.id)).scalars()) \
        == {course["p1"].id, bundle.id}


def test_the_fix_moves_a_removed_class_coupons_to_its_pack(db, refs, boss, course):
    bundle, _ = bundles.sell_as_parts(db, boss, course["whole"], [course["p1"].id, course["p2"].id])
    # as the server was before: an ended coupon left on the removed class
    old = Discount(name="INTR23", status="active", valid_from=datetime(2023, 5, 18), valid_to=datetime(2023, 6, 30),
                   value_percent=10)
    db.add(old)
    db.flush()
    db.add_all([DiscountItem(discount_id=old.id, item_id=course["whole"].id), DiscountCode(discount_id=old.id, code="INTR23")])
    db.commit()
    fix = _fix("pack_discounts")
    fix.run(db, boss, apply=False)
    assert db.get(DiscountItem, (old.id, course["whole"].id)) is not None  # a dry run changes nothing
    fix.run(db, boss, apply=True)
    assert db.get(DiscountItem, (old.id, course["whole"].id)) is None
    assert db.get(DiscountItem, (old.id, bundle.id)) is not None
    assert db.execute(select(ContentChange).where(ContentChange.item_id == course["whole"].id)
                      .order_by(ContentChange.id.desc())).scalars().first().after_json.get("discounts")
    fix.run(db, boss, apply=True)  # a second run finds nothing
    assert [d.item_id for d in db.execute(select(DiscountItem).where(DiscountItem.discount_id == old.id)).scalars()] == [bundle.id]


# ---------- a person's earnings ----------

def test_a_persons_earnings_show_a_wheel_that_adds_up_and_the_sales_on_their_own_tab(db, refs, boss, heads, boss_client):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    _sell(db, boss, cls)
    _sell(db, boss, cls, "second@example.org")
    wheel = revenue.person_wheel(db, refs["guru"])
    assert len(wheel) == 1 and wheel[0]["currency"] == "INR" and wheel[0]["sales"] == 2
    assert wheel[0]["total"] == Decimal("2000.00")
    assert sum(s["amount"] for s in wheel[0]["slices"]) == wheel[0]["total"]
    parts = {s["label"]: s["amount"] for s in wheel[0]["slices"]}
    # each 1000: share 40% of 619.92 = 247.97, less 10% TDS (24.80)
    assert parts["Their share, after TDS"] == Decimal("446.34") and parts["TDS kept from their share"] == Decimal("49.60")
    assert parts["Payment Gateway Charge"] == Decimal("110.00")
    page = boss_client.get(f"/revenue/person/{refs['guru']}").text
    assert "Sales of their classes, all added up" in page and "<svg" in page and "Their share, after TDS" in page
    assert "<h2>Sales and their split</h2>" not in page
    sales_tab = boss_client.get(f"/revenue/person/{refs['guru']}?tab=sales").text
    assert "<h2>Sales and their split</h2>" in sales_tab and "<svg" not in sales_tab


# ---------- an exception for several classes ----------

def test_a_group_exception_covers_the_ticked_classes_and_a_class_own_exception_comes_first(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    guru = refs["guru"]
    old1, old2, new = (_class(db, boss, refs, t, teacher=guru) for t in ("Old one", "Old two", "New one"))
    old1.published_from, old2.published_from, new.published_from = datetime(2023, 1, 5), datetime(2023, 9, 1), datetime(2025, 2, 1)
    db.commit()
    found = [it.id for it, who in revenue.group_choices(db, guru, launched_before=date(2024, 4, 1))]
    assert found == [old1.id, old2.id]
    with pytest.raises(ValidationError, match="Tick the classes"):
        revenue.create_group_rule(db, boss, "Old classes", [], revenue.today(), None)
    with pytest.raises(ValidationError, match="name"):
        revenue.create_group_rule(db, boss, " ", [old1.id], revenue.today(), None)
    group = revenue.create_group_rule(db, boss, "Guru's classes before April 2024", [old1.id, old2.id], revenue.today(), None)
    revenue.add_rule_line(db, boss, group, heads["guru_s_revenue"].id, guru, Decimal("60"))
    assert revenue.find_rule(db, old1.id, None, revenue.today()).id == group.id
    assert revenue.find_rule(db, new.id, None, revenue.today()) is None
    entry = _sell(db, boss, old2)
    assert entry.rule_id == group.id
    # a class's own exception comes before the group's
    own = revenue.create_rule(db, boss, old1.id, None, revenue.today(), None)
    assert revenue.find_rule(db, old1.id, None, revenue.today()).id == own.id
    # its classes can change; a new version keeps them
    revenue.set_group_items(db, boss, group, [old2.id, new.id])
    assert {i.id for i in revenue.rule_items(db, group)} == {old2.id, new.id}
    later = revenue.copy_rule(db, boss, group, revenue.today() + timedelta(days=5))
    assert later.name == group.name and {i.id for i in revenue.rule_items(db, later)} == {old2.id, new.id}


def test_a_group_exception_is_made_on_its_own_page(db, refs, boss, heads, boss_client):
    _site_rates(db, boss, heads)
    a = _class(db, boss, refs, "Old one", teacher=refs["guru"])
    a.published_from = datetime(2023, 1, 5)
    db.commit()
    assert "Make an exception for several classes" in boss_client.get("/revenue/rules").text
    page = boss_client.get(f"/revenue/rules/group?guru={refs['guru']}&launched_before=2024-04-01").text
    assert "Old one" in page and "launched 05 Jan 2023" in page and "Tick all shown" in page
    response = boss_client.post("/revenue/rules/group", data={
        "csrf_token": boss_client.token(page), "name": "Before April 2024", "item_id": [str(a.id)],
        "valid_from": revenue.today().isoformat()}, follow_redirects=False)
    rule = db.execute(select(SplitRule).where(SplitRule.name == "Before April 2024")).scalar_one()
    assert rule.item_id is None and response.headers["location"] == f"/revenue/rules/{rule.id}"
    assert db.execute(select(SplitRuleItem.item_id).where(SplitRuleItem.rule_id == rule.id)).scalar_one() == a.id
    detail = boss_client.get(f"/revenue/rules/{rule.id}").text
    assert "Class exception: Before April 2024" in detail and "Classes it is for" in detail and "Old one" in detail
    listing = boss_client.get("/revenue/rules").text
    assert "Before April 2024" in listing and "For 1 classes" in listing


# ---------- payments ----------

def test_a_payment_is_recorded_on_the_page_with_its_day(db, refs, boss, heads, boss_client):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    _sell(db, boss, cls)
    page = boss_client.get(f"/payouts/new?person={refs['guru']}&currency=INR&year=all").text
    assert "Record a payment to" in page and "Paid on" in page and "Request" not in page
    line_ids = [str(s["line"].id) for s in revenue.unpaid_shares(db, refs["guru"], "INR")]
    response = boss_client.post("/payouts/new", data={
        "csrf_token": boss_client.token(page), "contributor_id": str(refs["guru"]), "currency": "INR",
        "line_id": line_ids, "paid_on": "2025-06-30", "reference": ""}, follow_redirects=False)
    payout = db.execute(select(Payout)).scalar_one()
    assert response.headers["location"] == f"/payouts/{payout.id}"
    assert payout.status == "paid" and payout.paid_on == date(2025, 6, 30) and payout.approved_by is None
    detail = boss_client.get(f"/payouts/{payout.id}").text
    assert "Approve" not in detail and "Recorded by mistake?" in detail
    assert "Waiting for approval" not in boss_client.get("/payouts").text


# ---------- reviews ----------

def test_reviews_have_no_hidden_tab_and_a_shown_one_can_be_rejected(db, refs, boss, boss_client):
    from tests.conftest import make_class
    item = make_class(db, boss, "Beginners Lessons")
    fan = make_account(db, "fan@example.org", "customer")
    review = community.save_review(db, fan, item, 5, "Lovely")
    community.moderate(db, boss, review.id, "approve")
    page = boss_client.get("/reviews?state=approved").text
    assert "Hidden" not in page and ">Hide<" not in page and ">Reject<" in page
    boss_client.post(f"/reviews/{review.id}/reject", data={"csrf_token": boss_client.token(page), "back": "/reviews"})
    db.expire_all()
    assert db.get(RatingReview, review.id).moderation_status == "rejected"
    assert boss_client.post(f"/reviews/{review.id}/hide", data={"csrf_token": boss_client.token(page)}).status_code == 404


# ---------- certificates ----------

def test_certificates_are_one_row_per_customer_and_class_with_a_download_count(db, refs, boss, boss_client):
    from tests.conftest import make_class
    cls = make_class(db, boss, "Kathak Basics")
    meera = make_account(db, "meera@example.org", "customer")
    for n in range(3):
        db.add(CertificateDownload(account_id=meera.id, item_id=cls.id, name_on_certificate="Meera K",
                                   downloaded_at=datetime(2026, 1, 1 + n)))
    db.add(CertificateDownload(account_id=meera.id, item_id=None, name_on_certificate="Meera K",
                               downloaded_at=datetime(2025, 5, 1)))
    db.commit()
    page = boss_client.get("/certificates").text
    assert "<th>Class</th>" in page and "<th>Order</th>" not in page
    assert '<h1>Certificates <span class="count">2</span></h1>' in page
    assert "Kathak Basics" in page and '<td class="num">3</td>' in page and "Not recorded" in page
    assert "Kathak Basics" in boss_client.get("/certificates?q=kathak").text


def test_the_fix_gives_an_old_certificate_its_class_where_the_customer_bought_one(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    one, two = _class(db, boss, refs, "Only class"), _class(db, boss, refs, "Second class")
    _sell(db, boss, one, "single@example.org")
    _sell(db, boss, one, "double@example.org")
    _sell(db, boss, two, "double@example.org")
    single, double = (db.execute(select(revenue.Account).where(revenue.Account.email == e)).scalar_one()
                      for e in ("single@example.org", "double@example.org"))
    db.add_all([CertificateDownload(account_id=single.id, name_on_certificate="S", downloaded_at=datetime(2024, 1, 1),
                                    legacy_id=1),
                CertificateDownload(account_id=double.id, name_on_certificate="D", downloaded_at=datetime(2024, 1, 1),
                                    legacy_id=2)])
    db.commit()
    fix = _fix("certificate_class")
    fix.run(db, apply=False)
    assert db.execute(select(CertificateDownload.item_id).where(CertificateDownload.legacy_id == 1)).scalar_one() is None
    fix.run(db, apply=True)
    found = dict(db.execute(select(CertificateDownload.legacy_id, CertificateDownload.item_id)).all())
    assert found == {1: one.id, 2: None}


# ---------- orders ----------

def test_a_checkout_past_the_limit_shows_as_unpaid_and_is_closed_by_the_list(db, refs, boss, boss_client):
    from app.models import Order
    from tests.conftest import make_class
    from tests.test_review18 import _sale
    cls = make_class(db, boss, "Odissi")
    buyer = make_account(db, "late@example.com", "customer")
    order = _sale(db, buyer, cls, "OPEN-1", status="initiated")
    order.created_at = datetime.utcnow() - timedelta(days=3)
    db.commit()
    page = boss_client.get("/orders?status=unpaid").text
    assert "OPEN-1" in page and "Close them as abandoned" not in page
    db.expire_all()
    assert db.get(Order, order.id).status == "abandoned"
    assert sales.NOT_PAID == ("initiated", "abandoned")
