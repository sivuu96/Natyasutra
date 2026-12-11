"""Revenue share in layers (2026-12-11): site rates, a guru's own share, class exceptions; forward only;
each sale keeps the percentages it used; the old site's full rules kept as history; and the switch
script (db/revenue_layers.py)."""

import re
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import mailer, revenue, sales
from app.content import ValidationError
from app.main import app
from app.models import (
    Collection, Contributor, DeductionHead, ItemContributor, Rate, RevenueEntry, RevenueLine, SplitRule, SplitRuleLine,
)
from app.pricing import set_price
from tests.conftest import make_account, make_class

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "db"))
import revenue_layers  # noqa: E402

START = date(2026, 1, 1)
HEADS = (  # code, stage, pays a person (as on the old site)
    ("payment_gateway_charge", "off_the_top", False), ("gst", "off_the_top", False),
    ("marketing_expense", "off_the_top", False), ("guru_s_revenue", "share", True),
    ("admin_s_revenue", "share", False), ("tds", "from_share", False),
)
SITE = {"payment_gateway_charge": "5.5", "gst": "18", "marketing_expense": "20", "guru_s_revenue": "40", "tds": "10"}


@pytest.fixture
def boss(db):
    return make_account(db, "sudheesh@invis.in", "superadmin")


@pytest.fixture
def heads(db):
    found = {}
    for n, (code, stage, payee) in enumerate(HEADS):
        found[code] = DeductionHead(code=code, title=code.replace("_", " ").title(), stage=stage,
                                    is_payee_line=payee, sort_order=n + 1)
        db.add(found[code])
    db.commit()
    return found


def _site_rates(db, boss, heads, on=START):
    for code, pct in SITE.items():
        revenue.set_rate(db, boss, heads[code].id, Decimal(pct), on, allow_past=True)


def _person(db, name):
    person = Contributor(contributor_type="guru", display_name=name, status="active")
    db.add(person)
    db.commit()
    return person.id


def _class(db, boss, refs, title, teacher=None, price="1000", live=True):
    cls = make_class(db, boss, title)
    if live:
        cls.status = "published"
    if teacher:
        db.add(ItemContributor(item_id=cls.id, contributor_id=teacher, role_id=refs["primary"]))
    db.commit()
    set_price(db, cls, boss, {"access": "subscription", "price": price, "period_value": "1", "period_unit": "years"})
    return cls


def _sell(db, boss, cls, email="meera@example.org"):
    if not db.execute(select(revenue.Account).where(revenue.Account.email == email)).scalars().first():
        make_account(db, email, "customer")
    order = sales.record_offline_sale(db, boss, {"email": email, "item_id": cls.id, "price_kind": "fresh",
                                                 "currency": "INR", "amount": None, "reference": "UTR1", "free": False})
    line_id = db.execute(select(revenue.OrderItem.id).where(revenue.OrderItem.order_id == order.id)).scalar_one()
    return db.execute(select(RevenueEntry).where(RevenueEntry.order_item_id == line_id)).scalar_one_or_none()


def _lines(db, entry):
    return {(h.code, rl.contributor_id): rl for rl, h, _ in revenue.entries_for_lines(db, [entry.order_item_id])[0][1]}


# ---------- the layers ----------

def test_a_sale_is_split_by_the_site_rates_and_keeps_its_percentages(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    entry = _sell(db, boss, cls)
    assert entry is not None and entry.rule_id is None  # from the rates alone
    lines, g = _lines(db, entry), refs["guru"]
    # 1000: gateway 5.5% (55.00), GST 18% of 945 (170.10), marketing 20% of 774.90 (154.98); 619.92 left
    assert lines[("payment_gateway_charge", None)].amount == Decimal("55.00")
    assert lines[("gst", None)].amount == Decimal("170.10")
    assert lines[("marketing_expense", None)].amount == Decimal("154.98")
    assert lines[("guru_s_revenue", g)].amount == Decimal("247.97")    # the standard 40%
    assert lines[("admin_s_revenue", None)].amount == Decimal("371.95")  # what is left: 60%
    assert lines[("tds", g)].amount == Decimal("24.80")                # 10% of the guru's share
    assert lines[("guru_s_revenue", g)].percent == Decimal("40") and lines[("guru_s_revenue", g)].rate_id
    assert lines[("admin_s_revenue", None)].percent == Decimal("60") and lines[("admin_s_revenue", None)].rate_id is None


def test_a_gurus_own_share_wins_and_can_go_back_to_the_standard(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    today = revenue.today()
    revenue.set_rate(db, boss, heads["guru_s_revenue"].id, Decimal("0"), today, contributor_id=refs["guru"])
    revenue.set_rate(db, boss, heads["guru_s_revenue"].id, None, today + timedelta(days=30), contributor_id=refs["guru"])

    def guru_pct(on):
        _, parts = revenue.resolve(db, cls.id, None, on)
        return next(p.percent for p in parts if p.head.code == "guru_s_revenue")
    assert guru_pct(today) == 0
    assert guru_pct(today + timedelta(days=30)) == 40  # back to the standard share
    assert revenue.share_summary(db, refs["guru"])["own"].percent == 0


def test_a_class_exception_sets_marketing_and_shares_and_the_rest_comes_from_the_rates(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    co = _person(db, "Co Teacher")
    cls = _class(db, boss, refs, "Sita's Voice", teacher=refs["guru"])
    rule = revenue.create_rule(db, boss, cls.id, None, revenue.today(), None)
    revenue.add_rule_line(db, boss, rule, heads["marketing_expense"].id, None, Decimal("0"))
    revenue.add_rule_line(db, boss, rule, heads["guru_s_revenue"].id, refs["guru"], Decimal("70"))
    revenue.add_rule_line(db, boss, rule, heads["guru_s_revenue"].id, co, Decimal("5"))
    entry = _sell(db, boss, cls)
    assert entry.rule_id == rule.id
    lines = _lines(db, entry)
    assert lines[("payment_gateway_charge", None)].percent == Decimal("5.5")  # still the site's
    assert lines[("marketing_expense", None)].amount == 0
    assert lines[("guru_s_revenue", refs["guru"])].percent == 70 and lines[("guru_s_revenue", co)].percent == 5
    assert lines[("admin_s_revenue", None)].percent == 25                       # what is left
    assert ("tds", co) in lines                                                  # TDS on every payee
    with pytest.raises(ValidationError, match="more than 100"):
        revenue.add_rule_line(db, boss, revenue.copy_rule(db, boss, rule, revenue.today() + timedelta(days=1)),
                              heads["guru_s_revenue"].id, _person(db, "Third"), Decimal("30"))


def test_an_exception_cannot_set_tds_or_the_platform_share(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    rule = revenue.create_rule(db, boss, cls.id, None, revenue.today(), None)
    for code in ("tds", "admin_s_revenue"):
        with pytest.raises(ValidationError, match="Choose what the line is for"):
            revenue.add_rule_line(db, boss, rule, heads[code].id, None, Decimal("5"))
    with pytest.raises(ValidationError, match="what is left"):
        revenue.set_rate(db, boss, heads["admin_s_revenue"].id, Decimal("60"), revenue.today())


def test_only_the_main_teacher_is_paid_without_an_exception(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    co_role = db.execute(select(revenue.DimRole).where(revenue.DimRole.code == "co_teacher")).scalar_one()
    co = _person(db, "Co Teacher")
    cls = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    db.add(ItemContributor(item_id=cls.id, contributor_id=co, role_id=co_role.id))
    db.commit()
    payees = [k[1] for k in _lines(db, _sell(db, boss, cls)) if k[0] == "guru_s_revenue"]
    assert payees == [refs["guru"]]


def test_a_class_with_nobody_to_pay_is_listed_and_not_split(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "No Teacher Yet")
    assert revenue.split_today(db, cls.id) is None
    assert cls in revenue.no_rule_items(db)
    assert _sell(db, boss, cls) is None  # waits on the Revenue page


# ---------- forward only ----------

def test_changes_start_today_or_later(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    yesterday = revenue.today() - timedelta(days=1)
    with pytest.raises(ValidationError, match="today or later"):
        revenue.set_rate(db, boss, heads["gst"].id, Decimal("12"), yesterday)
    with pytest.raises(ValidationError, match="today or later"):
        revenue.set_rate(db, boss, heads["guru_s_revenue"].id, Decimal("50"), yesterday, contributor_id=refs["guru"])
    with pytest.raises(ValidationError, match="today or later"):
        revenue.create_rule(db, boss, cls.id, None, yesterday, None)


def test_what_a_sale_used_is_locked(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    today = revenue.today()
    rate = revenue.set_rate(db, boss, heads["gst"].id, Decimal("12"), today)
    rule = revenue.create_rule(db, boss, cls.id, None, today, None)
    revenue.add_rule_line(db, boss, rule, heads["marketing_expense"].id, None, Decimal("10"))
    entry = _sell(db, boss, cls)
    assert _lines(db, entry)[("gst", None)].rate_id == rate.id
    with pytest.raises(ValidationError, match="already used"):
        revenue.set_rate(db, boss, heads["gst"].id, Decimal("5"), today)
    with pytest.raises(ValidationError, match="used this rate"):
        revenue.delete_rate(db, boss, rate)
    with pytest.raises(ValidationError, match="Sales have used this exception"):
        revenue.add_rule_line(db, boss, rule, heads["guru_s_revenue"].id, refs["guru"], Decimal("50"))
    with pytest.raises(ValidationError, match="Set an end date"):
        revenue.set_rule_dates(db, boss, rule, None, False)
    later = revenue.copy_rule(db, boss, rule, today + timedelta(days=7))
    assert rule.valid_to == today + timedelta(days=6) and later.kind == "exception"
    revenue.add_rule_line(db, boss, later, heads["guru_s_revenue"].id, refs["guru"], Decimal("50"))  # not used yet
    before = {k: (v.amount, v.percent) for k, v in _lines(db, entry).items()}
    revenue.set_rate(db, boss, heads["gst"].id, Decimal("5"), today + timedelta(days=1))
    assert {k: (v.amount, v.percent) for k, v in _lines(db, entry).items()} == before  # the sale never moves
    future = revenue.set_rate(db, boss, heads["tds"].id, Decimal("2"), today + timedelta(days=3))
    revenue.delete_rate(db, boss, future)  # not used and not started: can be taken back
    assert db.get(Rate, future.id) is None


def test_old_site_rules_still_split_their_dates_and_cannot_change(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    old = revenue.create_rule(db, boss, cls.id, None, START, None, kind="full")
    for code, who, pct in (("gst", None, "18"), ("guru_s_revenue", refs["guru"], "60"), ("admin_s_revenue", None, "40")):
        db.add(SplitRuleLine(rule_id=old.id, head_id=heads[code].id, contributor_id=who, percent=Decimal(pct)))
    db.commit()
    rule, parts = revenue.resolve(db, cls.id, None, revenue.today())
    assert rule.id == old.id and {p.head.code for p in parts} == {"gst", "guru_s_revenue", "admin_s_revenue"}
    for attempt in (lambda: revenue.add_rule_line(db, boss, old, heads["gst"].id, None, Decimal("5")),
                    lambda: revenue.copy_rule(db, boss, old, revenue.today()),
                    lambda: revenue.set_rule_dates(db, boss, old, None, False)):
        with pytest.raises(ValidationError, match="old site"):
            attempt()
    exception = revenue.create_rule(db, boss, cls.id, None, revenue.today(), None)
    assert revenue.find_rule(db, cls.id, None, revenue.today()).id == exception.id  # an exception comes first


# ---------- the pages ----------

@pytest.fixture
def boss_client(db, refs, boss):
    client = TestClient(app)
    token = lambda html: re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)  # noqa: E731
    client.post("/login", data={"email": boss.email, "csrf_token": token(client.get("/login").text)})
    pin = [p for to, p in mailer._outbox if to == boss.email][-1]
    client.post("/login/code", data={"pin": pin, "csrf_token": token(client.get("/login/code").text)})
    client.token = token
    return client


def test_rates_and_shares_are_set_on_their_pages(db, refs, boss, heads, boss_client):
    c = boss_client
    page = c.get("/revenue/rates").text
    assert "There are no site rates yet" in page and 'href="/revenue/rates"' in page  # in the sidebar
    today = revenue.today().isoformat()
    for code, pct in SITE.items():
        c.post("/revenue/rates/set", data={"csrf_token": c.token(page), "head_id": heads[code].id, "percent": pct,
                                           "valid_from": today})
    page = c.get("/revenue/rates").text
    assert "5.5%" in page and "40%" in page and "What is left after the guru" in page
    person = c.get(f"/people/{refs['guru']}?tab=bank").text
    assert "The standard share: <strong>40%</strong>" in person
    c.post("/revenue/rates/set", data={"csrf_token": c.token(person), "head_id": heads["guru_s_revenue"].id,
                                       "contributor_id": refs["guru"], "percent": "0", "valid_from": today,
                                       "note": "Not paid by sales"})
    person = c.get(f"/people/{refs['guru']}?tab=bank").text
    assert "Their own share: <strong>0%</strong>" in person and "Not paid by sales" in person
    assert "Guru Test" in c.get("/revenue/rates").text  # listed with their own share
    past = c.post("/revenue/rates/set", data={"csrf_token": c.token(person), "head_id": heads["gst"].id, "percent": "1",
                                              "valid_from": "2020-01-01"}, follow_redirects=True).text
    assert "today or later" in past


def test_a_class_exception_page(db, refs, boss, heads, boss_client):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "Sita's Voice", teacher=refs["guru"])
    c = boss_client
    listing = c.get("/revenue/rules").text
    assert "Class exceptions" in listing and "Old site rules (history)" in listing
    made = c.post("/revenue/rules/new", data={"csrf_token": c.token(listing), "item_id": cls.id,
                                              "valid_from": revenue.today().isoformat()}, follow_redirects=False)
    rule_url = made.headers["location"]
    page = c.get(rule_url).text
    c.post(f"{rule_url}/lines/add", data={"csrf_token": c.token(page), "head_id": heads["guru_s_revenue"].id,
                                          "contributor_id": refs["guru"], "percent": "75"})
    page = c.get(rule_url).text
    assert "Class exception: Sita&#39;s Voice" in page and "75%" in page and "The whole split" in page
    assert "What is left" in page and "The rates" in page


# ---------- the switch script ----------

def _full_rule(db, heads, item_id, valid_from, top, payees, platform):
    rule = SplitRule(item_id=item_id, kind="full", valid_from=valid_from, is_active=True)
    db.add(rule)
    db.flush()
    for code, pct in top.items():
        db.add(SplitRuleLine(rule_id=rule.id, head_id=heads[code].id, percent=Decimal(pct)))
    for who, pct in payees.items():
        db.add(SplitRuleLine(rule_id=rule.id, head_id=heads["guru_s_revenue"].id, contributor_id=who, percent=Decimal(pct)))
        db.add(SplitRuleLine(rule_id=rule.id, head_id=heads["tds"].id, contributor_id=who, percent=Decimal("10")))
    db.add(SplitRuleLine(rule_id=rule.id, head_id=heads["admin_s_revenue"].id, percent=Decimal(platform)))
    db.commit()
    return rule


def test_the_switch_script_moves_old_rules_onto_the_layers(db, refs, boss, heads):
    rama, hari = _person(db, "Rama"), _person(db, "Hari")
    standard = {"payment_gateway_charge": "5.5", "gst": "18", "marketing_expense": "20"}
    plain = _class(db, boss, refs, "Plain", teacher=refs["guru"])
    special = _class(db, boss, refs, "Sita's Voice", teacher=rama)
    hari1 = _class(db, boss, refs, "Miyawaki", teacher=hari)
    hari2 = _class(db, boss, refs, "Miyawaki Live", teacher=hari)
    stale = _class(db, boss, refs, "Old workshop", teacher=refs["guru"])
    gone = _class(db, boss, refs, "Not live", teacher=refs["guru"], live=False)
    old = date(2025, 1, 1)
    _full_rule(db, heads, plain.id, old, standard, {refs["guru"]: "40"}, "60")
    _full_rule(db, heads, special.id, old, {**standard, "marketing_expense": "0"}, {rama: "75"}, "25")
    _full_rule(db, heads, hari1.id, old, {**standard, "marketing_expense": "15"}, {hari: "0"}, "100")
    _full_rule(db, heads, hari2.id, old, standard, {hari: "0"}, "100")
    _full_rule(db, heads, stale.id, old, {**standard, "payment_gateway_charge": "4"}, {refs["guru"]: "40"}, "60")
    _full_rule(db, heads, gone.id, old, {**standard, "marketing_expense": "15"}, {refs["guru"]: "40"}, "60")
    cutover = revenue.today()

    dry = revenue_layers.run(db, cutover, None, apply=False)
    assert db.execute(select(Rate)).first() is None  # a dry run saves nothing
    assert len(dry["exceptions"]) == 2

    report = revenue_layers.run(db, cutover, boss, apply=True)
    assert report["check_failed"] == [] and report["classes_checked"] == 5
    assert report["site_rates"]["payment_gateway_charge"] == "5.5"
    assert [o["person"] for o in report["own_shares"]] == ["Hari"]          # 0% on all their classes
    assert sorted(e["item"] for e in report["exceptions"]) == ["Miyawaki", "Sita's Voice"]
    assert report["moved_to_site_rates"] == {"payment_gateway_charge 4.000% -> 5.5%": 1}
    assert report["not_live_classes_to_rates"] == 1 and report["ended_rules"] == 6
    assert all(r.valid_to == cutover - timedelta(days=1) for r in db.execute(
        select(SplitRule).where(SplitRule.kind == "full")).scalars())
    guru_pct = lambda cls: next(p.percent for p in revenue.resolve(db, cls.id, None, cutover)[1]  # noqa: E731
                                if p.head.code == "guru_s_revenue")
    assert guru_pct(plain) == 40 and guru_pct(special) == 75 and guru_pct(hari1) == 0 and guru_pct(hari2) == 0
    assert revenue_layers.run(db, cutover, boss, apply=True)["stopped"].startswith("Rates exist already")


def test_the_switch_script_is_a_dry_run_from_the_command_line(db, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["revenue_layers.py", "--apply"])
    monkeypatch.setenv("DATABASE_URL", str(db.get_bind().url))
    assert revenue_layers.main() == 2  # --apply needs --by
    assert "--by" in capsys.readouterr().err
