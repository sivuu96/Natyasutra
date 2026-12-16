"""Speed review of 2026-12-16: the pages that were slow over long date ranges or many classes give the same
answers as before, reading what they share once.

- Revenue > Rules lists the live classes that couldn't be split today with each class's shared lookups
  (rates, heads, rules in force, main teachers) read once for all of them.
- A guru's wheel and class table on the Sales summary come from one read of their sales' lines.
- Making a payout reads the person's unpaid shares once for the years, the list and the total."""

from decimal import Decimal

from app import revenue
from tests.test_review14 import _class, _person, _sell, _site_rates, boss, boss_client, heads  # noqa: F401


def _live(db):
    from sqlalchemy import select
    from app.models import Collection, Item
    return list(db.execute(select(Item).join(Collection, Collection.item_id == Item.id).where(
        Collection.kind == "programme", Item.status == "published", Item.deleted_at.is_(None))
        .order_by(Item.title)).scalars())


def test_classes_that_cant_be_split_are_the_same_as_checking_each_one(db, refs, boss, heads, boss_client):
    _site_rates(db, boss, heads)
    taught = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    nobody = _class(db, boss, refs, "No Teacher Yet")
    own = _class(db, boss, refs, "Paid By Exception")
    rule = revenue.create_rule(db, boss, own.id, None, revenue.today(), None)
    revenue.add_rule_line(db, boss, rule, heads["guru_s_revenue"].id, _person(db, "Visiting Guru"), Decimal("40"))
    grouped = _class(db, boss, refs, "Paid By Group")
    group = revenue.create_group_rule(db, boss, "A group", [grouped.id], revenue.today(), None)
    revenue.add_rule_line(db, boss, group, heads["guru_s_revenue"].id, _person(db, "Group Guru"), Decimal("30"))
    one_by_one = [item for item in _live(db) if revenue.split_today(db, item.id) is None]
    found = revenue.no_rule_items(db)
    assert found == one_by_one and nobody in found
    assert taught not in found and own not in found and grouped not in found
    assert "revenue_memo" not in db.info  # nothing kept after the check
    page = boss_client.get("/revenue/rules").text
    assert "No Teacher Yet" in page


def test_a_gurus_wheel_and_classes_read_once_give_the_same_answer(db, refs, boss, heads, boss_client):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    _sell(db, boss, cls, "one@example.org")
    _sell(db, boss, cls, "two@example.org")
    slices = revenue.person_slices(db, refs["guru"], None, None)
    assert len(slices) == 2
    assert revenue.person_wheel(db, refs["guru"], slices=slices) == revenue.person_wheel(db, refs["guru"])
    assert revenue.person_classes(db, refs["guru"], slices=slices) == revenue.person_classes(db, refs["guru"])
    row, = revenue.person_classes(db, refs["guru"])
    assert (row["item"].id, row["sales"], row["new"]) == (cls.id, 2, 2)
    page = boss_client.get(f"/insights/sales?tab=gurus&person={refs['guru']}").text
    assert "Kathak Basics" in page


def test_making_a_payout_lists_the_same_years_and_shares(db, refs, boss, heads, boss_client):
    _site_rates(db, boss, heads)
    cls = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    _sell(db, boss, cls)
    unpaid = revenue.unpaid_shares(db, refs["guru"], "INR")
    assert revenue.years_of(unpaid) == revenue.unpaid_years(db, refs["guru"], "INR")
    (year, total), = revenue.years_of(unpaid)
    assert total == sum(s["net"] for s in unpaid) > 0
    page = boss_client.get(f"/payouts/new?person={refs['guru']}&currency=INR").text
    assert revenue.fy_label(year) in page and "Kathak Basics" in page
