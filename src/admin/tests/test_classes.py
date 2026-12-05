import pytest

from app import classes as svc
from app.content import ValidationError
from app.models import Collection, ContentChange, Item, Membership, Price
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


def test_a_new_class_starts_as_not_ready(db, people):
    cls = svc.create_class(db, people["admin"], "Mohiniyattam for Adults")
    assert cls.status == "draft" and cls.visibility == "hidden"
    assert db.get(Collection, cls.id).kind == "programme"
    assert cls.slug == "mohiniyattam-for-adults"


def test_publishing_is_blocked_until_the_required_checks_pass(db, people, refs):
    cls = make_class(db, people["admin"])
    with pytest.raises(ValidationError) as blocked:
        svc.update_details(db, cls, people["admin"], {**ready_details(db, cls, refs, teacher=False),
                                                      "status": "published"})
    message = str(blocked.value)
    assert "teacher" in message and "live video" in message and "price" in message
    db.expire_all()
    assert db.get(Item, cls.id).status == "draft"


def test_a_class_with_teacher_video_and_price_can_go_live(db, people, refs):
    cls = make_class(db, people["admin"])
    video = make_video(db, "Lesson 1")
    svc.add_video(db, cls, video.id, people["admin"])
    svc.set_price(db, cls, people["superadmin"], {"access": "pay_once", "price": "1500"})
    svc.update_details(db, cls, people["admin"], {**ready_details(db, cls, refs),
                                                  "status": "published"})
    db.expire_all()
    assert db.get(Item, cls.id).status == "published"
    publish = db.query(ContentChange).filter_by(item_id=cls.id, action="publish").one()
    assert publish.changed_fields == {"fields": ["status"]} or "status" in publish.changed_fields["fields"]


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


def test_preview_can_be_toggled(db, people):
    cls = make_class(db, people["admin"])
    video = make_video(db, "Free lesson")
    svc.add_video(db, cls, video.id, people["admin"])
    svc.toggle_preview(db, cls, video.id, people["admin"])
    assert db.get(Membership, (cls.id, video.id)).is_preview is True
    svc.toggle_preview(db, cls, video.id, people["admin"])
    assert db.get(Membership, (cls.id, video.id)).is_preview is False


def test_a_trailer_must_belong_to_the_class_and_is_unique_across_classes(db, people):
    first = make_class(db, people["admin"], "First class")
    second = make_class(db, people["admin"], "Second class")
    video = make_video(db, "Trailer clip")
    svc.add_video(db, first, video.id, people["admin"])
    with pytest.raises(ValidationError, match="not in this class"):
        svc.set_trailer(db, second, video.id, people["admin"])
    svc.set_trailer(db, first, video.id, people["admin"])
    svc.add_video(db, second, video.id, people["admin"])
    with pytest.raises(ValidationError, match="already the trailer"):
        svc.set_trailer(db, second, video.id, people["admin"])


def test_removing_the_trailer_video_clears_the_trailer(db, people):
    cls = make_class(db, people["admin"])
    video = make_video(db, "Trailer clip")
    svc.add_video(db, cls, video.id, people["admin"])
    svc.set_trailer(db, cls, video.id, people["admin"])
    svc.remove_video(db, cls, video.id, people["admin"])
    db.expire_all()
    assert db.get(Collection, cls.id).trailer_item_id is None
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
    cls = make_class(db, people["admin"])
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
