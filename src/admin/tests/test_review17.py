"""Bundles in the class lists (review, 2026-12-12): no separate Bundles page. A priced collection of
classes shows in the list of the section its classes are in, marked "Bundle", and opens its own page.
An unpriced collection (a group for browsing, such as Gita Govinda) does not show."""

import pytest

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


# ---------- reviews: a message that names the review, repeats marked, one per person (2026-12-12) ----------

def _reviews(db, n, email="fan@example.org", legacy=True):
    from app.models import Item, RatingReview
    from tests.conftest import make_account
    from datetime import datetime, timedelta
    from sqlalchemy import select as sel
    from app.models import Account
    fan = db.execute(sel(Account).where(Account.email == email)).scalars().first() or make_account(db, email, "customer")
    item = db.get(Item, 1) if db.get(Item, 1) else None
    found = []
    for k in range(n):
        r = RatingReview(item_id=item.id, account_id=fan.id, rating=5, legacy_id=(100 + k) if legacy else None,
                         created_at=datetime(2021, 5, 26) + timedelta(minutes=k))
        db.add(r)
        found.append(r)
    db.commit()
    return fan, item, found


def test_approving_names_the_review_and_what_is_still_waiting(db, refs, boss, heads, boss_client):
    from tests.conftest import make_class
    make_class(db, boss, "Beginners Lessons")
    fan, item, (first, second) = _reviews(db, 2)
    page = boss_client.get("/reviews").text
    after = boss_client.post(f"/reviews/{first.id}/approve",
                             data={"csrf_token": boss_client.token(page), "back": "/reviews"}).text
    assert "Approved: fan@example.org&#39;s review of Beginners Lessons. It shows on the site. 1 still waiting." in after


def test_repeats_from_the_same_person_are_marked(db, refs, boss, heads, boss_client):
    from app import community
    from tests.conftest import make_class
    make_class(db, boss, "Beginners Lessons")
    fan, item, rows = _reviews(db, 3)
    _, _, (single,) = _reviews(db, 1, "other@example.org")
    marks = community.repeats(db, rows + [single])
    assert [marks[r.id] for r in rows] == [(1, 3), (2, 3), (3, 3)] and single.id not in marks
    assert "Same person: review 2 of 3" in boss_client.get("/reviews").text
    assert "Same person: review 3 of 3" in boss_client.get(f"/classes/{item.id}?tab=reviews").text


def test_one_review_per_person_a_new_one_replaces_theirs(db, refs, boss, heads):
    from app import community
    from app.content import ValidationError
    from app.models import RatingReview
    from tests.conftest import make_class, make_account
    item = make_class(db, boss, "Beginners Lessons")
    fan = make_account(db, "fan@example.org", "customer")
    first = community.save_review(db, fan, item, 4, "Good")
    community.moderate(db, boss, first.id, "approve")
    again = community.save_review(db, fan, item, 5, " Even better ")
    assert again.id == first.id and again.rating == 5 and again.review_text == "Even better"
    assert again.moderation_status == "pending"                      # changed, so it is looked at again
    assert db.query(RatingReview).count() == 1
    with pytest.raises(ValidationError, match="1 to 5"):
        community.save_review(db, fan, item, 6, "")
    # there is no Hide any more (review, 2026-12-13): Reject takes a shown review off the site
    community.moderate(db, boss, first.id, "approve")
    community.moderate(db, boss, first.id, "reject")
    assert db.get(RatingReview, first.id).moderation_status == "rejected"
    with pytest.raises(ValidationError, match="Unknown action"):
        community.moderate(db, boss, first.id, "hide")


# ---------- times in India time (2026-12-12) ----------

def test_saved_moments_show_in_india_time_and_old_site_times_as_kept():
    from datetime import datetime
    from app import fmt
    assert fmt.at(datetime(2026, 12, 11, 19, 30)) == "12 Dec 2026, 01:00"      # saved in UTC by the admin
    assert fmt.at_day(datetime(2026, 12, 11, 19, 30)) == "12 Dec 2026"
    assert fmt.at(datetime(2021, 5, 26, 10, 0)) == "26 May 2021, 10:00"        # from the old site: as kept
    assert fmt.at(None) == "—"


def test_the_activity_log_shows_india_time(db, refs, boss, heads, boss_client):
    from datetime import datetime
    from app.models import AdminAction
    db.add(AdminAction(actor_id=boss.id, action="test.thing", created_at=datetime(2026, 12, 11, 19, 30)))
    db.commit()
    page = boss_client.get("/activity?view=admin").text
    assert "12 Dec 2026, 01:00" in page and "India time" in page
