"""Bundles (2026-12-11): a collection of classes with a price. Each class has a set part of the money,
filled in from the class prices and changeable, adding up to 100 before it can be sold; each part is
split by that class's own share; a buyer gets every class, and a class they already have runs to the
later end; classes added later are for new buyers only."""

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app import bundles, items, revenue, sales
from app.content import ValidationError
from app.models import Entitlement, ItemContributor, Membership, OrderItem, RevenueEntry, RevenueLine
from app.pricing import set_price
from tests.conftest import make_account, make_collection
from tests.test_review14 import START, _class, _person, _sell, _site_rates, boss, boss_client, heads  # noqa: F401

YEAR = {"access": "subscription", "period_value": "1", "period_unit": "years"}


def _bundle(db, boss, classes, price="3000", title="Kathak and Odissi"):
    bundle = make_collection(db, boss, "collection", title)
    for cls in classes:
        items.add_member(db, bundle, boss, cls.id, None)
    if price:
        set_price(db, bundle, boss, {**YEAR, "price": price})
    return bundle


@pytest.fixture
def shop(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    guru_a, guru_b = _person(db, "Guru A"), _person(db, "Guru B")
    kathak = _class(db, boss, refs, "Kathak Basics", guru_a, price="1000")
    odissi = _class(db, boss, refs, "Odissi Basics", guru_b, price="3000")
    return {"a": guru_a, "b": guru_b, "kathak": kathak, "odissi": odissi}


def _entitlements(db, email, item_id):
    account = db.execute(select(revenue.Account).where(revenue.Account.email == email)).scalar_one()
    return list(db.execute(select(Entitlement).where(Entitlement.account_id == account.id,
                                                     Entitlement.item_id == item_id)
                           .order_by(Entitlement.id)).scalars())


# ---------- the parts ----------

def test_parts_are_filled_from_the_class_prices_and_add_up_to_100(db, boss, shop):
    bundle = _bundle(db, boss, [shop["kathak"], shop["odissi"]])
    assert bundles.problems(db, bundle.id) == ["No part set for Kathak Basics, Odissi Basics.",
                                               "The parts add up to 0%, not 100%."]
    bundles.fill_from_prices(db, bundle, boss)
    assert [Decimal(m.share_percent) for m, _ in bundles.classes(db, bundle.id)] == [Decimal("25"), Decimal("75")]
    assert bundles.problems(db, bundle.id) == []


def test_rounding_goes_to_the_last_class(db, refs, boss, shop):
    third = _class(db, boss, refs, "Bharatanatyam Basics", shop["a"], price="1000")
    bundle = _bundle(db, boss, [shop["kathak"], third, _class(db, boss, refs, "Mohiniyattam", shop["b"], "1000")])
    bundles.fill_from_prices(db, bundle, boss)
    parts = [Decimal(m.share_percent) for m, _ in bundles.classes(db, bundle.id)]
    assert parts == [Decimal("33.333"), Decimal("33.333"), Decimal("33.334")] and sum(parts) == 100


def test_parts_are_checked_when_saved(db, boss, shop):
    bundle = _bundle(db, boss, [shop["kathak"], shop["odissi"]])
    k, o = shop["kathak"].id, shop["odissi"].id
    for bad, message in (("abc", "must be a number"), ("120", "between 0 and 100"), ("12.3456", "3 decimal")):
        with pytest.raises(ValidationError, match=message):
            bundles.set_shares(db, bundle, boss, {f"share_{k}": bad, f"share_{o}": "50"})
        db.rollback()
    bundles.set_shares(db, bundle, boss, {f"share_{k}": "40", f"share_{o}": "50%"})
    assert bundles.problems(db, bundle.id) == ["The parts add up to 90%, not 100%."]


def test_a_bundle_is_not_sold_until_its_parts_add_up(db, boss, shop):
    bundle = _bundle(db, boss, [shop["kathak"], shop["odissi"]])
    bundles.set_shares(db, bundle, boss, {f"share_{shop['kathak'].id}": "40", f"share_{shop['odissi'].id}": "50"})
    with pytest.raises(ValidationError, match="can't be sold yet.*90%"):
        _sell(db, boss, bundle)


def test_only_classes_go_in_a_collection_and_a_bundle_is_never_free(db, boss, shop):
    album = make_collection(db, boss, "album", "Ragas")
    bundle = _bundle(db, boss, [shop["kathak"]], price=None)
    assert [i.id for i in items.addable(db, bundle.id, None, member_kinds=("programme",))] == [shop["odissi"].id]
    with pytest.raises(ValidationError, match="Only classes"):
        items.add_member(db, bundle, boss, album.id, None)
    with pytest.raises(ValidationError, match="can't be free"):
        set_price(db, bundle, boss, {"access": "free"})
    assert bundle.id not in [i.id for i in items.sellable_items(db)]  # no price: just a list of classes
    set_price(db, bundle, boss, {**YEAR, "price": "3000"})
    assert bundle.id in [i.id for i in items.sellable_items(db)]


# ---------- the money ----------

def test_each_class_part_is_split_by_its_own_share(db, boss, heads, shop):
    bundle = _bundle(db, boss, [shop["kathak"], shop["odissi"]], price="2000")
    bundles.fill_from_prices(db, bundle, boss)                     # 25% and 75%
    revenue.set_rate(db, boss, heads["guru_s_revenue"].id, Decimal("60"), START, contributor_id=shop["b"], allow_past=True)
    entry = _sell(db, boss, bundle)
    assert entry is not None and entry.rule_id is None and Decimal(entry.gross_amount) == 2000
    lines = list(db.execute(select(RevenueLine).where(RevenueLine.entry_id == entry.id)).scalars())
    assert sum(Decimal(l.amount) for l in lines  # TDS is part of the guru's line, so it isn't added again
               if db.get(revenue.DeductionHead, l.head_id).stage != "from_share") == 2000
    by_class = {}
    for line in lines:
        by_class.setdefault(line.item_id, []).append(line)
    assert set(by_class) == {shop["kathak"].id, shop["odissi"].id}
    assert {Decimal(l.item_percent) for l in by_class[shop["kathak"].id]} == {Decimal("25")}
    # the same as selling each class on its own for its part: 500 and 1500
    for cls, amount in ((shop["kathak"], "500"), (shop["odissi"], "1500")):
        _, parts = revenue.resolve(db, cls.id, None, revenue.today())
        alone = {(p["head"].code, p["contributor_id"]): p["amount"] for p in revenue.split(Decimal(amount), parts)}
        got = {(h.code, l.contributor_id): Decimal(l.amount) for l in by_class[cls.id]
               for h in [db.get(revenue.DeductionHead, l.head_id)]}
        assert got == alone
    guru_b = [l for l in by_class[shop["odissi"].id] if l.contributor_id == shop["b"]
              and db.get(revenue.DeductionHead, l.head_id).code == "guru_s_revenue"][0]
    assert Decimal(guru_b.percent) == 60                          # Guru B's own share, in the bundle too
    # a class's sales include its part of bundle sales
    found = db.execute(revenue.entries_query(item_id=shop["odissi"].id)).all()
    assert [e.id for e, *_ in found] == [entry.id]


def test_no_money_is_worked_out_if_a_class_cant_be_split(db, refs, boss, shop):
    nobody = _class(db, boss, refs, "No Teacher Yet", None, price="1000")
    bundle = _bundle(db, boss, [shop["kathak"], nobody], price="2000")
    bundles.fill_from_prices(db, bundle, boss)
    assert _sell(db, boss, bundle) is None                         # shows under "sales not split" instead
    assert db.execute(select(RevenueLine)).first() is None


# ---------- access ----------

def test_a_buyer_gets_every_class_and_keeps_a_later_end(db, boss, shop):
    email = "meera@example.org"
    make_account(db, email, "customer")
    _sell(db, boss, shop["kathak"], email)                         # a year of Kathak first
    own = _entitlements(db, email, shop["kathak"].id)[0]
    own.access_end = own.access_end + timedelta(days=400)          # and it runs longer than a bundle would
    db.commit()
    bundle = _bundle(db, boss, [shop["kathak"], shop["odissi"]])
    bundles.fill_from_prices(db, bundle, boss)
    _sell(db, boss, bundle, email)
    whole = _entitlements(db, email, bundle.id)[0]
    odissi = _entitlements(db, email, shop["odissi"].id)[0]
    kathak = _entitlements(db, email, shop["kathak"].id)[-1]
    assert odissi.access_end == whole.access_end and odissi.order_item_id == whole.order_item_id
    assert kathak.access_end == own.access_end                     # the later end
    # a renewal carries on from the bundle's end, for every class in it
    _sell(db, boss, bundle, email)
    again = _entitlements(db, email, shop["odissi"].id)[-1]
    assert again.access_end > odissi.access_end + timedelta(days=360)


def test_classes_added_later_are_for_new_buyers_and_taken_out_stay(db, refs, boss, shop):
    bundle = _bundle(db, boss, [shop["kathak"], shop["odissi"]])
    bundles.fill_from_prices(db, bundle, boss)
    _sell(db, boss, bundle, "first@example.org")
    later = _class(db, boss, refs, "Kuchipudi Basics", shop["a"], price="1000")
    items.add_member(db, bundle, boss, later.id, None)
    with pytest.raises(ValidationError, match="No part set for Kuchipudi"):
        _sell(db, boss, bundle, "second@example.org")              # its part must be set first
    db.rollback()
    bundles.fill_from_prices(db, bundle, boss)
    _sell(db, boss, bundle, "second@example.org")
    assert _entitlements(db, "first@example.org", later.id) == []
    assert len(_entitlements(db, "second@example.org", later.id)) == 1
    items.remove_member(db, bundle, boss, shop["odissi"].id)
    assert _entitlements(db, "first@example.org", shop["odissi"].id)[0].status == "active"


def test_a_refund_that_takes_access_takes_every_class(db, boss, shop):
    bundle = _bundle(db, boss, [shop["kathak"], shop["odissi"]])
    bundles.fill_from_prices(db, bundle, boss)
    entry = _sell(db, boss, bundle)
    order = db.get(revenue.Order, db.get(OrderItem, entry.order_item_id).order_id)
    sales.refund(db, order, boss, None, True, "Changed their mind")
    assert {e.status for i in (bundle.id, shop["kathak"].id, shop["odissi"].id)
            for e in _entitlements(db, "meera@example.org", i)} == {"revoked"}
    assert db.get(RevenueEntry, entry.id).status != "calculated"


# ---------- the pages ----------

def test_the_classes_tab_sets_the_parts_and_the_sale_shows_each_class(db, boss, shop, boss_client):
    c = boss_client
    just_a_list = _bundle(db, boss, [shop["kathak"]], price=None, title="Kathak Corner")
    page = c.get(f"/collections/{just_a_list.id}?tab=members").text
    assert "Part of the money" in page and "Not ready to sell" not in page   # no price: just a list
    page = c.get(f"/collections/{just_a_list.id}?tab=pricing").text
    assert "Give it a price to sell it as a bundle" in page and 'value="free"' not in page
    bundle = _bundle(db, boss, [shop["kathak"], shop["odissi"]])
    page = c.get(f"/collections/{bundle.id}?tab=members").text
    assert ">Classes<" in page and "Part of the money" in page and "Not ready to sell" in page
    assert "Parts add up to 100%" in page                          # the publish checks
    c.post(f"/items/{bundle.id}/members/fill", data={"csrf_token": c.token(page)})
    page = c.get(f"/collections/{bundle.id}?tab=members").text
    assert 'value="25"' in page and 'value="75"' in page and "Not ready to sell" not in page
    c.post(f"/items/{bundle.id}/members/shares", data={"csrf_token": c.token(page), f"share_{shop['kathak'].id}": "30",
                                                       f"share_{shop['odissi'].id}": "70"})
    assert Decimal(db.get(Membership, (bundle.id, shop["kathak"].id)).share_percent) == 30
    entry = _sell(db, boss, bundle)
    order_id = db.get(OrderItem, entry.order_item_id).order_id
    order = c.get(f"/orders/{order_id}").text
    assert "Kathak Basics · 30% of the bundle" in order and "Odissi Basics · 70% of the bundle" in order
    assert "<strong>Odissi Basics (70%)</strong>" in c.get("/revenue").text
    new = c.get("/orders/new?q=Kathak and").text
    assert "Kathak and Odissi" in new


# ---------- live classes only, and stopping ----------

def test_only_live_classes_are_sold_in_a_bundle(db, refs, boss, shop):
    removed = _class(db, boss, refs, "Old Abhinaya", shop["a"], price="1000")
    bundle = _bundle(db, boss, [shop["kathak"], shop["odissi"], removed])
    bundles.fill_from_prices(db, bundle, boss)                     # all three live: 20, 60, 20
    removed.status = "archived"
    db.commit()
    assert bundles.problems(db, bundle.id) == ["Classes that are not live have no part: Old Abhinaya.",
                                               "The parts add up to 80%, not 100%."]
    bundles.fill_from_prices(db, bundle, boss)                     # the removed class drops out
    assert db.get(Membership, (bundle.id, removed.id)).share_percent is None
    assert bundles.problems(db, bundle.id) == []
    _sell(db, boss, bundle)
    assert _entitlements(db, "meera@example.org", removed.id) == []
    assert len(_entitlements(db, "meera@example.org", shop["odissi"].id)) == 1
    bundles.set_shares(db, bundle, boss, {f"share_{shop['kathak'].id}": "25", f"share_{shop['odissi'].id}": "75",
                                          f"share_{removed.id}": "10"})
    assert db.get(Membership, (bundle.id, removed.id)).share_percent is None   # not live: no part


def test_stop_selling_makes_it_a_list_again(db, boss, shop, boss_client):
    c = boss_client
    bundle = _bundle(db, boss, [shop["kathak"], shop["odissi"]])
    bundles.fill_from_prices(db, bundle, boss)
    _sell(db, boss, bundle)
    page = c.get(f"/collections/{bundle.id}?tab=pricing").text
    assert "Stop selling" in page
    c.post(f"/items/{bundle.id}/pricing/stop", data={"csrf_token": c.token(page)})
    assert not bundles.is_bundle(db, bundle.id) and bundle.id not in [i.id for i in items.sellable_items(db)]
    assert "Give it a price to sell it as a bundle" in c.get(f"/collections/{bundle.id}?tab=pricing").text
    assert _entitlements(db, "meera@example.org", shop["odissi"].id)[0].status == "active"
    with pytest.raises(ValidationError, match="Only a bundle"):
        from app.pricing import stop_selling
        stop_selling(db, shop["kathak"], boss)
