"""Bundles in the class lists (review, 2026-12-12): no separate Bundles page. A priced collection of
classes shows in the list of the section its classes are in, marked "Bundle", and opens its own page.
An unpriced collection (a group for browsing, such as Gita Govinda) does not show."""

from app import bundles, classes
from app.models import Collection, Membership
from app.pricing import set_price
from tests.conftest import make_collection
from tests.test_review14 import _class, _person, _site_rates, boss, boss_client, heads  # noqa: F401


def _bundle(db, boss, title, members, price="9000"):
    item = make_collection(db, boss, "collection", title)
    for n, cls in enumerate(members):
        db.add(Membership(collection_item_id=item.id, item_id=cls.id, display_order=n))
    db.commit()
    if price:
        set_price(db, item, boss, {"access": "subscription", "price": price, "period_value": "1",
                                   "period_unit": "years"})
        bundles.fill_from_prices(db, item, boss)
    return item


def _in_dance(db, refs, *items):
    for item in items:
        db.get(Collection, item.id).area_id = refs["dance"]
    db.commit()


def test_a_priced_bundle_is_listed_with_the_classes_of_its_section(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    guru = _person(db, "Guru P")
    p1 = _class(db, boss, refs, "Part One", guru, price="5000")
    p2 = _class(db, boss, refs, "Part Two", guru, price="5000")
    _in_dance(db, refs, p1, p2)
    pack = _bundle(db, boss, "Both Parts", [p1, p2])
    browse = _bundle(db, boss, "Just Browsing", [p1], price=None)
    rows = {r.item.id: r for r in classes.list_classes(db, area_id=refs["dance"], with_bundles=True)}
    assert pack.id in rows and browse.id not in rows and p1.id in rows
    row = rows[pack.id]
    assert row.bundle and row.link == f"/collections/{pack.id}" and row.video_count == 2
    assert row.teacher == "Guru P" and row.price.startswith("₹9,000")
    assert not rows[p1.id].bundle and rows[p1.id].link == f"/classes/{p1.id}"
    # not in another section, not in workshops, and only when asked for
    assert pack.id not in {r.item.id for r in classes.list_classes(db, area_id=refs["music"], with_bundles=True)}
    assert pack.id not in {r.item.id for r in classes.list_classes(db, area_id=refs["dance"])}
    # filtered by its classes' teacher, and by name
    assert pack.id in {r.item.id for r in classes.list_classes(db, area_id=refs["dance"], with_bundles=True,
                                                               teacher_id=guru)}
    assert pack.id not in {r.item.id for r in classes.list_classes(db, "Two", area_id=refs["dance"],
                                                                   with_bundles=True)}


def test_a_bundle_that_cannot_be_sold_needs_attention(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    guru = _person(db, "Guru P")
    p1 = _class(db, boss, refs, "Part One", guru, price="5000")
    p2 = _class(db, boss, refs, "Part Two", guru, price="5000")
    _in_dance(db, refs, p1, p2)
    pack = _bundle(db, boss, "Both Parts", [p1, p2])
    assert pack.id not in {r.item.id for r in classes.list_classes(db, attention_only=True, area_id=refs["dance"],
                                                                   with_bundles=True)}
    db.execute(Membership.__table__.update().where(Membership.collection_item_id == pack.id)
               .values(share_percent=10))
    db.commit()
    rows = {r.item.id: r for r in classes.list_classes(db, attention_only=True, area_id=refs["dance"],
                                                       with_bundles=True)}
    assert pack.id in rows and rows[pack.id].missing


def test_the_dance_list_page_shows_the_bundle_label(db, refs, boss, heads, boss_client):
    _site_rates(db, boss, heads)
    guru = _person(db, "Guru P")
    p1 = _class(db, boss, refs, "Part One", guru, price="5000")
    p2 = _class(db, boss, refs, "Part Two", guru, price="5000")
    _in_dance(db, refs, p1, p2)
    pack = _bundle(db, boss, "Both Parts", [p1, p2])
    page = boss_client.get("/classes/section/dance").text
    assert f'href="/collections/{pack.id}"' in page and "badge-bundle" in page and "2 classes" in page
    assert "badge-bundle" not in boss_client.get("/workshops").text


def test_a_bundle_page_belongs_to_the_section_of_its_classes(db, refs, boss, heads, boss_client):
    _site_rates(db, boss, heads)
    guru = _person(db, "Guru P")
    p1 = _class(db, boss, refs, "Part One", guru, price="5000")
    p2 = _class(db, boss, refs, "Part Two", guru, price="5000")
    _in_dance(db, refs, p1, p2)
    pack = _bundle(db, boss, "Both Parts", [p1, p2])
    page = boss_client.get(f"/collections/{pack.id}").text
    assert "badge-bundle" in page and 'href="/classes/section/dance"' in page
    browse = _bundle(db, boss, "Just Browsing", [p1], price=None)
    assert "badge-bundle" not in boss_client.get(f"/collections/{browse.id}").text


# ---------- artists' tags (review, 2026-12-12) ----------

def test_an_artist_has_tags_in_the_search_engines_box(db, refs, boss, heads, boss_client):
    from app import people
    from app.models import Contributor, ContributorTag
    person = db.get(Contributor, _person(db, "Guru T"))
    people.save_contributor(db, boss, person, {}, {}, "kathak guru, Kathak guru, lucknow gharana")
    assert people.contributor_tags(db, person.id) == "kathak guru, lucknow gharana"
    page = boss_client.get(f"/people/{person.id}").text
    box = page[page.index("Search engines and sharing"):]
    assert 'name="tags"' in box and "lucknow gharana" in box
    people.save_contributor(db, boss, person, {}, {}, "")
    assert db.query(ContributorTag).filter_by(contributor_id=person.id).count() == 0
