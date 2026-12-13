"""Review of 2026-12-13 (third round): the Sales summary in tabs under the dates and the overview. What sold
(areas follow the class sections, Beyond Dance its own row, India and Abroad by where the buyer lives,
items filtered by area or name), Where customers are (a tree: country, state, city), and Earned by gurus
and artists, where picking a person shows their classes sold in the same dates."""

from decimal import Decimal

import pytest
from sqlalchemy import select

from app import reports, revenue
from app.models import Collection, DimClassArea, DimCountry, DimState, Profile
from tests.conftest import make_account
from tests.test_review14 import _class, _sell, _site_rates, boss, boss_client, heads  # noqa: F401


@pytest.fixture
def places(db):
    india = DimCountry(alpha_2="IN", name="India")
    usa = DimCountry(alpha_2="US", name="United States")
    db.add_all([india, usa])
    db.flush()
    kerala = DimState(country_id=india.id, name="Kerala")
    db.add(kerala)
    db.commit()
    return {"india": india.id, "usa": usa.id, "kerala": kerala.id}


def _buyer(db, email, country, state=None, city=None):
    account = make_account(db, email, "customer")
    db.add(Profile(account_id=account.id, country_id=country, state_id=state, city=city))
    db.commit()
    return email


def _in_section(db, cls, code, label):
    area = db.execute(select(DimClassArea).where(DimClassArea.code == code)).scalar_one_or_none()
    if not area:
        area = DimClassArea(code=code, label=label, short_label=label, category_domain=code, sort_order=3)
        db.add(area)
        db.flush()
    db.get(Collection, cls.id).area_id = area.id
    db.commit()


@pytest.fixture
def sold(db, refs, boss, heads, places):
    _site_rates(db, boss, heads)
    dance = _class(db, boss, refs, "Kathak Basics", teacher=refs["guru"])
    _in_section(db, dance, "dance", "Dance classes")
    culture = _class(db, boss, refs, "Miyawaki Forests", price="500")
    _in_section(db, culture, "culture", "Beyond Dance")
    kochi1 = _buyer(db, "a@example.org", places["india"], places["kerala"], "Kochi")
    kochi2 = _buyer(db, "b@example.org", places["india"], places["kerala"], " kochi ")
    austin = _buyer(db, "c@example.org", places["usa"], None, "Austin")
    _sell(db, boss, dance, kochi1)
    _sell(db, boss, dance, austin)
    _sell(db, boss, culture, kochi2)
    return {"dance": dance, "culture": culture}


def test_areas_follow_the_class_sections_with_india_and_abroad_by_where_the_buyer_lives(db, sold, boss_client):
    period, _ = reports.period_for("this_month")
    areas, items = reports.by_area_and_item(db, period)
    by_name = {a["name"]: a for a in areas}
    assert list(by_name) == ["Dance classes", "Beyond Dance"]  # in the sections' order
    assert (by_name["Dance classes"]["india"], by_name["Dance classes"]["abroad"]) == (1, 1)
    assert (by_name["Beyond Dance"]["india"], by_name["Beyond Dance"]["abroad"]) == (1, 0)
    assert by_name["Beyond Dance"]["inr"] == Decimal("500")
    total = reports.area_totals(areas)
    assert total["india"] + total["abroad"] == total["items"] == 3
    page = boss_client.get("/insights/sales").text
    assert "<th class=\"num\">India</th>" in page and "Beyond Dance" in page and "All areas" in page
    assert "Where customers are</a>" in page and "Earned by gurus and artists</a>" in page  # tabs
    assert "Discounts given" in page  # a tile, on every tab
    only = boss_client.get("/insights/sales?tab=sold&area=culture").text
    assert "Miyawaki Forests" in only and ">Kathak Basics<" not in only and "1 of 2" in only
    found = boss_client.get("/insights/sales?tab=sold&q=kathak").text
    assert ">Kathak Basics<" in found and ">Miyawaki Forests<" not in found


def test_a_bundle_counts_under_the_section_of_its_classes(db, refs, boss, sold):
    from app.models import Item, Membership
    pack = Item(kind="collection", slug="pack", title="The pack", status="published", visibility="public",
                created_by=boss.id)
    db.add(pack)
    db.flush()
    db.add(Collection(item_id=pack.id, kind="collection"))
    db.add(Membership(collection_item_id=pack.id, item_id=sold["culture"].id, display_order=1))
    db.commit()
    assert reports.item_areas(db, [pack.id])[pack.id] == ("culture", "Beyond Dance")


def test_where_customers_are_is_a_tree_of_country_state_and_city(db, sold, boss_client):
    period, _ = reports.period_for("this_month")
    tree = reports.places(db, period)
    india, usa = tree
    assert (india["name"], india["orders"], india["customers"]) == ("India", 2, 2)
    kerala, = india["children"]
    assert kerala["name"] == "Kerala"
    kochi, = kerala["children"]  # "Kochi" and " kochi " are one city
    assert kochi["orders"] == 2 and kochi["name"] in ("Kochi", "kochi")
    assert usa["name"] == "United States" and [c["name"] for c in usa["children"]] == ["Austin"]  # no states
    assert round(india["share"]) == 67
    page = boss_client.get("/insights/sales?tab=places").text
    assert "data-tree" in page and 'class="tree-toggle"' in page and 'data-parent="c' in page and "Austin" in page


def test_picking_a_guru_shows_their_classes_in_the_same_dates_adding_up_to_their_wheel(db, refs, sold, boss_client):
    period, _ = reports.period_for("this_month")
    rows = revenue.person_classes(db, refs["guru"], period.start.date(), period.last_day)
    wheel, = revenue.person_wheel(db, refs["guru"], period.start.date(), period.last_day)
    assert [r["item"].title for r in rows] == ["Kathak Basics"] and rows[0]["sales"] == 2
    assert rows[0]["takings_inr"] == wheel["total"]
    own = next(s["amount"] for s in wheel["slices"] if s["label"] == "Their share, after TDS")
    assert rows[0]["own_inr"] == own
    listing = boss_client.get("/insights/sales?tab=gurus&period=this_month").text
    assert f"tab=gurus&person={refs['guru']}" in listing and f'href="/people/{refs["guru"]}"' not in listing
    page = boss_client.get(f"/insights/sales?period=this_month&tab=gurus&person={refs['guru']}").text
    assert "Their classes sold" in page and "<svg" in page and "Kathak Basics" in page
    assert "Everyone&#39;s earnings in this period" in page or "Everyone's earnings in this period" in page
    assert 'name="person"' in page  # changing the dates keeps the person


def test_the_spreadsheet_has_the_buyers_country_and_state(db, sold, boss_client):
    text = boss_client.get("/insights/sales.csv?period=this_month").text
    header = text.splitlines()[0]
    assert "Country" in header and "State" in header
    assert "India,Kerala" in text and "United States," in text and "Beyond Dance" in text
