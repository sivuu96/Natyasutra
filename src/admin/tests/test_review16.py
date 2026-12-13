"""Selling a class as parts (2026-12-11): a class that also exists as smaller classes becomes a bundle of
them. The bundle takes the class's name, web address and prices; everyone who has the class keeps it and
gets the bundle and every part to the same end date; the class stops being sold and is removed, kept."""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app import bundles, pricing, sales
from app.content import ValidationError
from app.models import Collection, Entitlement, ItemContributor, Media, Membership, Price, RatingReview
from app.pricing import set_price
from tests.conftest import make_account, make_video
from tests.test_review14 import _class, _person, _sell, _site_rates, boss, boss_client, heads  # noqa: F401


@pytest.fixture
def course(db, refs, boss, heads):
    _site_rates(db, boss, heads)
    guru = _person(db, "Guru P")
    whole = _class(db, boss, refs, "Intermediate Lessons", guru, price="28000")
    set_price(db, whole, boss, {"access": "subscription", "price": "28000", "period_value": "1", "period_unit": "years",
                                "renewal_price": "20000"})
    part1 = _class(db, boss, refs, "Part I - Intermediate Lessons", guru, price="16000")
    part2 = _class(db, boss, refs, "Part II - Intermediate Lessons", guru, price="16000")
    other = _class(db, boss, refs, "Someone Else's Class", _person(db, "Guru Q"), price="5000")
    _lessons(db, whole, ["v1", "v2", "v3"])
    _lessons(db, part1, ["v1"])
    _lessons(db, part2, ["v2", "v3"])
    _lessons(db, other, ["v1"])
    return {"guru": guru, "whole": whole, "p1": part1, "p2": part2, "other": other}


def _lessons(db, cls, links):
    """Give a class lessons with these Vimeo links; the same link in two classes is the same video."""
    for n, link in enumerate(links):
        video = make_video(db, f"{cls.title} {link}")
        db.get(Media, video.id).external_ref = f"https://player.vimeo.com/video/{link}"
        db.add(Membership(collection_item_id=cls.id, item_id=video.id, display_order=n))
    db.commit()


def _access(db, email, item_id):
    account = db.execute(select(sales.Account).where(sales.Account.email == email)).scalar_one()
    return list(db.execute(select(Entitlement).where(Entitlement.account_id == account.id,
                                                     Entitlement.item_id == item_id, Entitlement.status == "active")
                           .order_by(Entitlement.id)).scalars())


def test_the_parts_offered_are_live_classes_with_the_same_teacher_that_share_its_videos(db, refs, boss, course):
    unrelated = _class(db, boss, refs, "Another Class By Guru P", course["guru"], price="3000")
    _lessons(db, unrelated, ["v9"])
    assert [i.id for i in bundles.part_choices(db, course["whole"])] == [course["p1"].id, course["p2"].id]
    # a part itself shares videos with only the whole class: one choice, so nothing to offer
    assert [i.id for i in bundles.part_choices(db, course["p1"])] == [course["whole"].id]
    assert bundles.part_choices(db, unrelated) == []


def test_sell_as_parts_is_shown_only_on_a_class_with_parts(db, refs, boss, course, boss_client):
    unrelated = _class(db, boss, refs, "Another Class By Guru P", course["guru"], price="3000")
    for item in (unrelated, course["p1"], course["other"]):
        assert "Sell as parts" not in boss_client.get(f"/classes/{item.id}?tab=more").text


def test_the_bundle_takes_the_class_place(db, boss, course):
    whole, slug = course["whole"], course["whole"].slug
    reviewer = make_account(db, "fan@example.org", "customer")
    db.add(RatingReview(item_id=whole.id, account_id=reviewer.id, rating=5, review_text="Lovely",
                        moderation_status="approved"))
    db.commit()
    bundle, owners = bundles.sell_as_parts(db, boss, whole, [course["p1"].id, course["p2"].id])
    assert [r.item_id for r in db.execute(select(RatingReview)).scalars()] == [bundle.id]   # reviews move
    assert owners == 0
    assert db.get(Collection, bundle.id).kind == "collection" and bundle.title == "Intermediate Lessons"
    assert bundle.slug == slug and whole.slug != slug and bundle.status == "published"
    assert [(i.id, Decimal(m.share_percent)) for m, i in bundles.classes(db, bundle.id)] == [
        (course["p1"].id, Decimal("50")), (course["p2"].id, Decimal("50"))]
    assert {(p.price_kind, Decimal(p.price_inr)) for p in pricing.active_prices(db, bundle.id)} == {
        ("fresh", Decimal("28000")), ("renewal", Decimal("20000"))}
    assert pricing.active_prices(db, whole.id) == [] and whole.status == "archived"
    assert db.execute(select(ItemContributor).where(ItemContributor.item_id == bundle.id)).scalars().first()
    assert bundles.problems(db, bundle.id) == []
    entry = _sell(db, boss, bundle)                                # sold like the class was
    assert entry is not None and Decimal(entry.gross_amount) == 28000


def test_people_who_have_the_class_get_every_part_to_the_same_end(db, boss, course):
    for email in ("a@example.org", "b@example.org", "old@example.org"):
        make_account(db, email, "customer")
        _sell(db, boss, course["whole"], email)
    _sell(db, boss, course["p2"], "b@example.org")                 # b has Part II already...
    b_part2 = _access(db, "b@example.org", course["p2"].id)[0]
    b_part2.access_end = b_part2.access_end + timedelta(days=500)  # ...for longer than the class
    old = _access(db, "old@example.org", course["whole"].id)[0]
    old.access_end = datetime.utcnow() - timedelta(days=1)         # and old's access has ended
    db.commit()
    a_class = _access(db, "a@example.org", course["whole"].id)[0]
    a_start, a_end, a_line = a_class.access_start, a_class.access_end, a_class.order_item_id
    bundle, owners = bundles.sell_as_parts(db, boss, course["whole"], [course["p1"].id, course["p2"].id])
    assert owners == 2
    # a clean substitution (review, 2026-12-13): the bundle takes the class's place, with the same start,
    # end and order; the parts come with those too. Nothing starts on the day of the switch.
    for item in (bundle, course["p1"], course["p2"]):
        got = _access(db, "a@example.org", item.id)
        assert [(e.access_start, e.access_end, e.order_item_id) for e in got] == [(a_start, a_end, a_line)]
    assert _access(db, "a@example.org", course["whole"].id) == []
    assert max(e.access_end for e in _access(db, "b@example.org", course["p2"].id)) == b_part2.access_end
    old_access = _access(db, "old@example.org", bundle.id)                       # ended: kept, moved
    assert len(old_access) == 1 and old_access[0].access_end < datetime.utcnow()
    assert _access(db, "old@example.org", course["p1"].id) == []
    # a renewal of the bundle carries on from their end
    order = sales.record_offline_sale(db, boss, {"email": "a@example.org", "item_id": bundle.id,
                                                 "price_kind": "renewal", "currency": "INR", "amount": None,
                                                 "reference": "UTR9", "free": False})
    assert order.total_inr == Decimal("20000")
    assert _access(db, "a@example.org", course["p1"].id)[-1].access_end > a_end + timedelta(days=360)


def test_what_can_be_sold_as_parts_is_checked(db, refs, boss, course):
    with pytest.raises(ValidationError, match="at least two"):
        bundles.sell_as_parts(db, boss, course["whole"], [course["p1"].id])
    with pytest.raises(ValidationError, match="share|same main teacher"):
        bundles.sell_as_parts(db, boss, course["whole"], [course["p1"].id, course["other"].id])
    unpriced = _class(db, boss, refs, "No Price Yet", course["guru"], price="1000")
    db.execute(Price.__table__.update().where(Price.item_id == unpriced.id).values(is_active=False))
    db.commit()
    with pytest.raises(ValidationError, match="no price"):
        bundles.sell_as_parts(db, boss, unpriced, [course["p1"].id, course["p2"].id])
    bundles.sell_as_parts(db, boss, course["whole"], [course["p1"].id, course["p2"].id])
    with pytest.raises(ValidationError, match="removed from the site already"):
        bundles.sell_as_parts(db, boss, course["whole"], [course["p1"].id, course["p2"].id])


def test_sell_as_parts_on_the_more_tab(db, boss, course, boss_client):
    c = boss_client
    page = c.get(f"/classes/{course['whole'].id}?tab=more").text
    assert "Sell as parts" in page and "Part I - Intermediate Lessons" in page
    assert "Someone Else" not in page
    done = c.post(f"/classes/{course['whole'].id}/sell-as-parts",
                  data={"csrf_token": c.token(page), "part_id": [str(course["p1"].id), str(course["p2"].id)]},
                  follow_redirects=False)
    bundle_id = db.execute(select(Membership.collection_item_id).where(Membership.item_id == course["p1"].id)).scalar()
    assert done.headers["location"] == f"/collections/{bundle_id}?tab=members"
    assert "Part of the money" in c.get(done.headers["location"]).text
    assert "Sell as parts" not in c.get(f"/classes/{course['whole'].id}?tab=more").text  # removed now


def test_the_card_names_lessons_in_no_part_and_free_videos_apart(db, boss, course, boss_client):
    whole = course["whole"]
    _lessons(db, whole, ["only-here"])
    trailer = make_video(db, "Free sample")
    db.get(Media, trailer.id).source, db.get(Media, trailer.id).external_ref = "youtube", "https://youtu.be/x"
    db.add(Membership(collection_item_id=whole.id, item_id=trailer.id, display_order=9))
    db.commit()
    found = bundles.left_out(db, whole, [course["p1"], course["p2"]])
    assert [v.title for v in found["paid"]] == ["Intermediate Lessons only-here"]
    assert [v.title for v in found["free"]] == ["Free sample"]
    page = boss_client.get(f"/classes/{whole.id}?tab=more").text
    assert "1 paid lesson in this class is in neither part" in page and "Intermediate Lessons only-here" in page
    assert "1 free YouTube video" in page


def test_every_discount_moves_to_the_pack_ended_ones_too(db, boss, course, boss_client):
    """Review, 2026-12-13: a clean substitution; before, ended discounts stayed on the removed class."""
    from app.models import Discount, DiscountAudience, DiscountItem
    whole = course["whole"]
    old = Discount(name="Special Offer 2023", status="active", valid_from=datetime(2023, 5, 18),
                   valid_to=datetime(2023, 6, 30), value_percent=10)
    running = Discount(name="Festival Offer", status="active", valid_from=datetime(2026, 1, 1), value_percent=10)
    db.add_all([old, running])
    db.flush()
    db.add_all([DiscountItem(discount_id=old.id, item_id=whole.id), DiscountItem(discount_id=running.id, item_id=whole.id),
                DiscountAudience(discount_id=running.id, rule="has_purchased_item", item_id=whole.id)])
    db.commit()
    page = boss_client.get(f"/classes/{whole.id}?tab=more").text
    assert "move to the pack, ended ones too: Festival Offer, Special Offer 2023" in page
    bundle, _ = bundles.sell_as_parts(db, boss, whole, [course["p1"].id, course["p2"].id])
    links = dict(db.execute(select(DiscountItem.discount_id, DiscountItem.item_id)).all())
    assert links == {old.id: bundle.id, running.id: bundle.id}
    assert db.execute(select(DiscountAudience.item_id)).scalar_one() == bundle.id


def test_the_script_gives_part_two_the_lesson_video_the_whole_class_plays(db, refs, boss, course):
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "db" / "fixes" / "intermediate_lessons.py"
    spec = importlib.util.spec_from_file_location("intermediate_lessons", path)
    fix = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fix)
    _lessons(db, course["whole"], [fix.RIGHT.rsplit("/", 1)[1]])
    _lessons(db, course["p2"], [fix.BROKEN.rsplit("/", 1)[1]])
    assert bundles.left_out(db, course["whole"], [course["p1"], course["p2"]])["paid"]
    assert fix.fix_video(db, boss, apply=True) == 1
    assert bundles.left_out(db, course["whole"], [course["p1"], course["p2"]])["paid"] == []
    assert fix.fix_video(db, boss, apply=False) == 0


def test_the_pack_page_offers_only_its_sections_classes_after_a_search_and_has_no_pages_box(db, refs, boss, course,
                                                                                            boss_client):
    c = boss_client
    for key in ("whole", "p1", "p2", "other"):
        db.get(Collection, course[key].id).area_id = refs["dance"]
    db.commit()
    more = c.get(f"/classes/{course['whole'].id}?tab=more").text
    assert "will be sold as a pack of the parts you ticked" in more and "Buyers still find it" in more
    bundle, _ = bundles.sell_as_parts(db, boss, course["whole"], [course["p1"].id, course["p2"].id])
    elsewhere = _class(db, boss, refs, "Baul Songs", course["guru"], price="900")
    db.get(Collection, elsewhere.id).area_id = refs["music"]
    db.commit()
    details = c.get(f"/collections/{bundle.id}").text
    assert 'id="pages"' not in details and "No pages yet" not in details
    page = c.get(f"/collections/{bundle.id}?tab=members").text
    assert "Search for the class to add" in page and "Add here" not in page
    found = c.get(f"/collections/{bundle.id}?tab=members&q=s").text
    assert "Someone Else" in found          # a class of the same section
    assert "Baul Songs" not in found         # another section's
    assert "Intermediate Lessons</td>" not in found  # the removed class


def test_the_pack_keeps_the_class_date_and_is_listed_with_its_classes_on_art_form_and_programme(db, refs, boss,
                                                                                                course):
    from app import artforms
    from app.models import Item, ItemCategory
    whole = course["whole"]
    db.get(Item, whole.id).published_from = datetime(2020, 3, 22, 14, 15)
    for key in ("whole", "p1", "p2"):
        db.get(Collection, course[key].id).level_id = refs["level"]
        db.add(ItemCategory(item_id=course[key].id, category_id=refs["kathak"], is_primary=True))
    db.commit()
    bundle, _ = bundles.sell_as_parts(db, boss, whole, [course["p1"].id, course["p2"].id])
    assert db.get(Item, bundle.id).published_from == datetime(2020, 3, 22, 14, 15)

    titles = [(i.title, c.kind) for i, c, _ in artforms.classes_of(db, refs["kathak"])]
    assert ("Intermediate Lessons", "collection") in titles and ("Part I - Intermediate Lessons", "programme") in titles
    assert ("Intermediate Lessons", "programme") not in titles  # the removed class
    assert [i.title for i, _, _ in artforms.classes_of(db, refs["kathak"], q="Part")] == [
        "Part I - Intermediate Lessons", "Part II - Intermediate Lessons"]
    assert not any(c.kind == "collection" for _, c, _ in artforms.classes_of(db, refs["kathak"], format="workshop"))
    row = next(r for r in artforms.classes_of(db, refs["kathak"]) if r[1].kind == "collection")
    assert row[2] is not None and row[2].id == refs["level"]
    listed = [(i.title, c.kind) for i, c, _ in artforms.classes_in(db, refs["level"])]
    assert ("Intermediate Lessons", "collection") in listed and len(listed) == 3
