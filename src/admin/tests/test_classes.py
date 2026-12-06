from datetime import datetime

import pytest

from app import classes as svc
from app import publishing
from app.content import ValidationError
from app.models import Collection, ContentChange, Item, Media, Membership, Price
from tests.conftest import make_account, make_class, make_video


@pytest.fixture
def people(db):
    return {
        "superadmin": make_account(db, "sudheesh@invis.in", "superadmin"),
        "admin": make_account(db, "anitha@invis.in", "admin"),
    }


def ready_details(db, cls, refs, teacher=True, description="Learn the basics."):
    form = {"title": cls.title, "short_description": description, "description": "",
            "status": "draft", "visibility": "public", "level_id": str(refs["level"]),
            "category_id": str(refs["kathak"]), "teacher_id": str(refs["guru"]) if teacher else ""}
    return form


def test_a_new_class_starts_as_not_live(db, people):
    cls = svc.create_class(db, people["admin"], "Mohiniyattam for Adults")
    assert cls.status == "draft" and cls.visibility == "public" and cls.published_from is None
    assert db.get(Collection, cls.id).kind == "programme"
    assert cls.slug == "mohiniyattam-for-adults"


def missing(db, cls):
    return lambda: svc.missing_for_publish(svc.checklist(db, cls.id))


NOW = datetime(2026, 12, 6, 10, 0)


def test_saving_details_never_publishes(db, people, refs):
    cls = make_class(db, people["admin"])
    svc.update_details(db, cls, people["admin"], {**ready_details(db, cls, refs), "status": "published"})
    db.expire_all()
    assert db.get(Item, cls.id).status == "draft"


def test_publishing_is_blocked_until_the_required_checks_pass(db, people, refs):
    cls = make_class(db, people["admin"])
    with pytest.raises(ValidationError) as blocked:
        publishing.publish_item(db, cls, people["admin"], {"action": "now"}, missing=missing(db, cls), now=NOW)
    message = str(blocked.value)
    assert "teacher" in message and "live video" in message and "price" in message
    db.rollback()
    db.expire_all()
    assert db.get(Item, cls.id).status == "draft"


def ready_class(db, people, refs):
    cls = make_class(db, people["admin"])
    video = make_video(db, "Lesson 1")
    svc.add_video(db, cls, video.id, people["admin"])
    svc.set_price(db, cls, people["superadmin"], {"access": "pay_once", "price": "1500"})
    svc.update_details(db, cls, people["admin"], ready_details(db, cls, refs))
    return cls


def test_a_class_with_teacher_video_and_price_can_go_live_now(db, people, refs):
    cls = ready_class(db, people, refs)
    message = publishing.publish_item(db, cls, people["admin"], {"action": "now"}, missing=missing(db, cls), now=NOW)
    db.expire_all()
    item = db.get(Item, cls.id)
    assert item.status == "published" and item.published_from == NOW and "live" in message
    assert publishing.state(item.status, item.published_from, item.published_to, NOW) == "live"
    publish = db.query(ContentChange).filter_by(item_id=cls.id, action="publish").one()
    assert "status" in publish.changed_fields["fields"]


def test_a_class_can_be_scheduled_and_goes_live_by_itself(db, people, refs):
    cls = ready_class(db, people, refs)
    message = publishing.publish_item(db, cls, people["admin"], {"action": "schedule", "when": "2026-12-25T09:30"},
                                      missing=missing(db, cls), now=NOW)
    db.expire_all()
    item = db.get(Item, cls.id)
    assert item.status == "published" and item.published_from == datetime(2026, 12, 25, 9, 30)
    assert "25 Dec 2026 at 09:30" in message
    assert publishing.state(item.status, item.published_from, None, NOW) == "scheduled"
    assert publishing.state(item.status, item.published_from, None, datetime(2026, 12, 25, 9, 30)) == "live"


def test_a_schedule_must_be_in_the_future_and_the_end_after_the_start(db, people, refs):
    cls = ready_class(db, people, refs)
    with pytest.raises(ValidationError, match="has passed"):
        publishing.publish_item(db, cls, people["admin"], {"action": "schedule", "when": "2026-12-01T09:00"}, now=NOW)
    with pytest.raises(ValidationError, match="must be after"):
        publishing.publish_item(db, cls, people["admin"], {"action": "now", "until": "2026-12-05T09:00"}, now=NOW)


def test_unpublish_takes_it_off_the_site(db, people, refs):
    cls = ready_class(db, people, refs)
    publishing.publish_item(db, cls, people["admin"], {"action": "now"}, missing=missing(db, cls), now=NOW)
    publishing.publish_item(db, cls, people["admin"], {"action": "unpublish"}, now=NOW)
    db.expire_all()
    item = db.get(Item, cls.id)
    assert item.status == "draft" and item.published_from is None
    assert db.query(ContentChange).filter_by(item_id=cls.id, action="unpublish").count() == 1


def test_publishing_a_class_can_publish_its_videos_too(db, people, refs):
    cls = make_class(db, people["admin"])
    video = make_video(db, "Lesson 1")
    video.status = "draft"
    db.commit()
    svc.add_video(db, cls, video.id, people["admin"])
    svc.set_price(db, cls, people["superadmin"], {"access": "pay_once", "price": "1500"})
    svc.update_details(db, cls, people["admin"], ready_details(db, cls, refs))
    message = publishing.publish_item(db, cls, people["admin"], {"action": "now"}, missing=missing(db, cls),
                                      also=[video], now=NOW)
    db.expire_all()
    assert db.get(Item, video.id).status == "published" and "with 1 video" in message


def test_details_change_is_logged_with_before_and_after(db, people, refs):
    cls = make_class(db, people["admin"])
    svc.update_details(db, cls, people["admin"], {**ready_details(db, cls, refs), "title": "Kathak Basics"})
    change = db.query(ContentChange).filter_by(item_id=cls.id, action="update").order_by(
        ContentChange.id.desc()).first()
    assert change.before_json["title"] == "Kathak Beginners"
    assert change.after_json["title"] == "Kathak Basics"


def test_videos_keep_their_order_and_can_move(db, people):
    cls = make_class(db, people["admin"])
    a, b, c = (make_video(db, t) for t in ("A", "B", "C"))
    for v in (a, b, c):
        svc.add_video(db, cls, v.id, people["admin"])
    svc.move_video(db, cls, c.id, "up", people["admin"])
    order = [v.id for v in svc.live_videos(db, cls.id)]
    assert order == [a.id, c.id, b.id]


def test_a_video_cannot_be_added_twice(db, people):
    cls = make_class(db, people["admin"])
    video = make_video(db, "Only once")
    svc.add_video(db, cls, video.id, people["admin"])
    with pytest.raises(ValidationError, match="already in this class"):
        svc.add_video(db, cls, video.id, people["admin"])


def youtube(db, video):
    db.get(Media, video.id).source = "youtube"
    db.get(Media, video.id).external_ref = "https://www.youtube.com/embed/abc"
    db.commit()
    return video


def test_a_class_s_youtube_videos_are_its_trailers_and_it_can_have_several(db, people):
    cls = make_class(db, people["admin"])
    lesson = make_video(db, "Lesson one")
    first, second = youtube(db, make_video(db, "Trailer one")), youtube(db, make_video(db, "Trailer two"))
    for video in (lesson, first, second):
        svc.add_video(db, cls, video.id, people["admin"])
    assert [db.get(Membership, (cls.id, v.id)).is_preview for v in (lesson, first, second)] == [False, True, True]
    assert svc.class_facts(db, [cls.id])[cls.id].trailers == 2
    detail = svc.class_detail(db, cls.id)
    assert [v["is_trailer"] for v in detail["videos"]] == [False, True, True]
    assert next(c for c in detail["checks"] if c.label == "Has a YouTube trailer").ok


def test_a_video_moved_to_youtube_becomes_a_trailer_in_its_classes(db, people):
    from app import catalogue
    cls = make_class(db, people["admin"])
    video = make_video(db, "Introduction")
    svc.add_video(db, cls, video.id, people["admin"])
    assert db.get(Membership, (cls.id, video.id)).is_preview is False
    catalogue.update_media(db, people["admin"], db.get(Item, video.id), db.get(Media, video.id), "Introduction",
                           {"source": "youtube", "external_ref": "https://www.youtube.com/watch?v=abcdefghijk"})
    assert db.get(Membership, (cls.id, video.id)).is_preview is True


def test_removing_a_trailer_keeps_the_video(db, people):
    cls = make_class(db, people["admin"])
    video = youtube(db, make_video(db, "Trailer clip"))
    svc.add_video(db, cls, video.id, people["admin"])
    svc.remove_video(db, cls, video.id, people["admin"])
    db.expire_all()
    assert db.get(Membership, (cls.id, video.id)) is None
    assert db.get(Item, video.id) is not None  # the video itself is kept


def test_setting_a_price_keeps_the_old_one_as_inactive(db, people):
    cls = make_class(db, people["admin"])
    svc.set_price(db, cls, people["superadmin"], {"access": "subscription", "price": "500",
                                                 "period_value": "3", "period_unit": "months"})
    svc.set_price(db, cls, people["superadmin"], {"access": "subscription", "price": "600",
                                                 "period_value": "3", "period_unit": "months",
                                                 "renewal_price": "400"})
    active = svc.active_prices(db, cls.id)
    assert {(p.price_kind, float(p.price_inr)) for p in active} == {("fresh", 600.0), ("renewal", 400.0)}
    assert db.query(Price).filter_by(item_id=cls.id, is_active=False).count() == 1
    assert svc.price_summary(db, cls.id) == "₹600 for 3 months, renew for ₹400"


def test_free_and_pay_once_prices_read_plainly(db, people):
    cls = make_class(db, people["admin"], "Free workshop")
    db.get(Collection, cls.id).format = "workshop"  # a class is never free; a workshop can be
    db.commit()
    svc.set_price(db, cls, people["superadmin"], {"access": "free"})
    assert svc.price_summary(db, cls.id) == "Free"
    svc.set_price(db, cls, people["superadmin"], {"access": "pay_once", "price": "2,500"})
    assert svc.price_summary(db, cls.id) == "₹2,500, pay once"


def test_bad_price_inputs_get_a_plain_message(db, people):
    cls = make_class(db, people["admin"])
    with pytest.raises(ValidationError, match="must be a number"):
        svc.set_price(db, cls, people["superadmin"], {"access": "pay_once", "price": "lots"})
    with pytest.raises(ValidationError, match="how long access lasts"):
        svc.set_price(db, cls, people["superadmin"], {"access": "subscription", "price": "500",
                                                     "period_value": "", "period_unit": "months"})


def test_a_class_never_sold_can_be_deleted(db, people):
    from app import items
    cls = make_class(db, people["admin"], "Made by mistake")
    assert items.delete_blockers(db, cls.id) == []
    items.delete_item(db, cls, people["admin"])
    db.expire_all()
    assert db.get(Item, cls.id).deleted_at is not None  # the row and its history stay
    assert cls.id not in [r.item.id for r in svc.list_classes(db)]
    assert cls.id not in [r.item.id for r in svc.list_classes(db, status="archived")]
    with pytest.raises(LookupError):
        svc.get_class(db, cls.id)
    assert db.query(ContentChange).filter_by(item_id=cls.id, action="delete").count() == 1


def test_a_sold_class_can_only_be_removed_and_then_leaves_the_main_list(db, world):
    from app import items
    cls, admin = world["class"], people_admin(db)
    blockers = items.delete_blockers(db, cls.id)
    assert "1 order" in blockers and "1 review" in blockers
    with pytest.raises(ValidationError) as refused:
        items.delete_item(db, cls, admin)
    assert "Remove it from the site instead" in str(refused.value)
    db.expire_all()
    assert db.get(Item, cls.id).deleted_at is None
    items.archive(db, db.get(Item, cls.id), admin)
    assert cls.id not in [r.item.id for r in svc.list_classes(db)]
    assert cls.id in [r.item.id for r in svc.list_classes(db, status="archived")]


def people_admin(db):
    from app.models import Account
    return db.query(Account).filter_by(email="anitha@invis.in").one()
