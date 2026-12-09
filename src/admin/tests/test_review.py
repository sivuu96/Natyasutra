"""The first catalogue review (2026-12-06): class audio, the long description in titled sections,
no free dance classes, free video playlists (YouTube only), and teacher pages being published."""

from datetime import datetime

import pytest

from app import classes as svc
from app import items, pricing, publishing
from app.content import ValidationError
from app.models import Collection, ContentSection, Contributor, DimClassArea, DimSectionType, Item, ItemMedia, Media
from tests.conftest import make_account, make_class, make_video


@pytest.fixture
def admin(db):
    return make_account(db, "anitha@invis.in", "admin")


def make_audio(db, title):
    item = Item(kind="media", slug=title.lower().replace(" ", "-"), title=title, status="published", visibility="public")
    db.add(item)
    db.flush()
    db.add(Media(item_id=item.id, media_type="audio", source="upload", storage_key=f"legacy/audio/{title}.mp3"))
    db.commit()
    return item


def test_class_audio_keeps_its_order_and_the_download_wait_follows_the_section(db, refs, admin):
    cls = make_class(db, admin)
    db.get(Collection, cls.id).area_id = refs["dance"]
    db.commit()
    a, b = make_audio(db, "Alarippu"), make_audio(db, "Pushpanjali")
    svc.add_audio(db, cls, a.id, admin)
    svc.add_audio(db, cls, b.id, admin)
    svc.move_audio(db, cls, b.id, "up", admin)
    assert [x.id for _, x, _ in svc.class_audio(db, cls.id)] == [b.id, a.id]
    with pytest.raises(ValidationError, match="already in this class"):
        svc.add_audio(db, cls, a.id, admin)
    assert svc.audio_wait_days(db, db.get(Collection, cls.id)) == (14, False)
    svc.set_audio_wait(db, cls, admin, "7")
    assert svc.audio_wait_days(db, db.get(Collection, cls.id)) == (7, True)
    svc.set_audio_wait(db, cls, admin, "")
    assert svc.audio_wait_days(db, db.get(Collection, cls.id)) == (14, False)
    with pytest.raises(ValidationError, match="whole number"):
        svc.set_audio_wait(db, cls, admin, "two weeks")
    svc.remove_audio(db, cls, b.id, admin)
    assert [x.id for _, x, _ in svc.class_audio(db, cls.id)] == [a.id]
    assert db.get(ItemMedia, (cls.id, b.id, "audio")) is None


def sections_ready(db):
    db.add(DimSectionType(code="extra", label="Extra section"))
    db.commit()


def test_titled_sections_add_edit_move_and_keep_untouched_html(db, refs, admin):
    sections_ready(db)
    cls = make_class(db, admin)
    items.save_section(db, cls, admin, None, "Introduction", "First paragraph.\n\n- one\n- two")
    items.save_section(db, cls, admin, None, "Credits", "Music: G. S. Rajan")
    first, second = items.sections(db, cls.id)
    assert first.html_text == "<p>First paragraph.</p><ul><li>one</li><li>two</li></ul>"
    first.html_text = "<p>Old <b>formatting</b><br></p>"  # as loaded from the old site
    db.commit()
    assert items.save_section(db, cls, admin, first.id, "Introduction", items.section_text(first.html_text)) is False
    assert db.get(ContentSection, first.id).html_text == "<p>Old <b>formatting</b><br></p>"
    assert items.save_section(db, cls, admin, first.id, "INTRODUCTION", "New text") is True
    items.move_section(db, cls, admin, second.id, "up")
    assert [s.title for s in items.sections(db, cls.id)] == ["Credits", "INTRODUCTION"]
    items.remove_section(db, cls, admin, second.id)
    assert [s.title for s in items.sections(db, cls.id)] == ["INTRODUCTION"]
    other = make_class(db, admin, "Another class")
    with pytest.raises(ValidationError, match="not on this item"):
        items.save_section(db, other, admin, first.id, "x", "y")


def test_sections_move_without_two_holding_one_place(db, refs, admin):
    """The database lets no two sections of an item share a place (uq_section_position): a swap must
    never pass through that, as it did when the arrows gave a server error (review, 2026-12-08)."""
    sections_ready(db)
    cls = make_class(db, admin)
    for title in ("One", "Two", "Three"):
        items.save_section(db, cls, admin, None, title, "Text")
    one, two, three = items.sections(db, cls.id)
    items.move_section(db, cls, admin, one.id, "down")
    items.move_section(db, cls, admin, three.id, "up")
    assert [s.title for s in items.sections(db, cls.id)] == ["Two", "Three", "One"]
    assert [s.display_order for s in items.sections(db, cls.id)] == [0, 1, 2]
    items.remove_section(db, cls, admin, two.id)
    items.save_section(db, cls, admin, None, "Four", "Text")
    assert [(s.title, s.display_order) for s in items.sections(db, cls.id)] == [("Three", 0), ("One", 1), ("Four", 2)]


def test_sections_count_as_a_description_on_the_checklist(db, refs, admin):
    sections_ready(db)
    cls = make_class(db, admin)
    assert not svc.class_facts(db, [cls.id])[cls.id].has_description
    items.save_section(db, cls, admin, None, "Introduction", "About it.")
    assert svc.class_facts(db, [cls.id])[cls.id].has_description


def test_no_class_is_free_in_any_section_but_a_workshop_can_be(db, refs, admin):
    culture = DimClassArea(code="culture", label="Culture", short_label="Culture", category_domain="culture",
                           category_label="Topic")
    db.add(culture)
    db.commit()
    dance_class, workshop, culture_class = (make_class(db, admin, t) for t in ("Kathak", "Workshop", "Heritage"))
    db.get(Collection, dance_class.id).area_id = refs["dance"]
    db.get(Collection, workshop.id).area_id = refs["dance"]
    db.get(Collection, workshop.id).format = "workshop"
    db.get(Collection, culture_class.id).area_id = culture.id
    db.commit()
    with pytest.raises(ValidationError, match="can't be free"):
        pricing.set_price(db, dance_class, admin, {"access": "free"})
    db.rollback()
    pricing.set_price(db, workshop, admin, {"access": "free"})
    with pytest.raises(ValidationError, match="can't be free"):
        pricing.set_price(db, culture_class, admin, {"access": "free"})
    db.rollback()
    pricing.set_price(db, dance_class, admin, {"access": "pay_once", "price": "1500"})


def test_a_free_video_playlist_takes_only_youtube_videos_and_lists_under_free(db, refs, admin):
    with pytest.raises(ValidationError, match="section"):
        items.create_collection(db, admin, "video_playlist", "Kathak", area_id=None)
    db.rollback()
    playlist = items.create_collection(db, admin, "video_playlist", "Kathak", area_id=refs["dance"])
    vimeo = make_video(db, "Paid lesson")
    youtube = make_video(db, "Free Tarana")
    db.get(Media, youtube.id).source = "youtube"
    db.commit()
    assert [i.id for i in items.addable(db, playlist.id, ("video",))] == [youtube.id]
    with pytest.raises(ValidationError, match="Only YouTube"):
        items.add_member(db, playlist, admin, vimeo.id, ("video",))
    db.rollback()
    items.add_member(db, playlist, admin, youtube.id, ("video",))
    assert [m.id for _, m, _ in items.members(db, playlist.id)] == [youtube.id]
    assert [p.id for p, _ in items.free_playlists(db, refs["dance"])] == [playlist.id]
    assert items.free_playlists(db, refs["music"]) == []
    assert items.item_url(db, playlist) == f"/playlists/{playlist.id}"
    assert svc.list_classes(db, area_id=refs["dance"]) == []  # a playlist is not a class


def test_a_teacher_page_can_be_published_scheduled_and_taken_off(db, refs):
    person = db.get(Contributor, refs["guru"])
    assert person.profile_status == "draft"
    now = datetime(2026, 12, 6, 10, 0)
    publishing.publish_person(db, person, {"action": "schedule", "when": "2026-12-10T08:00"}, now=now)
    assert publishing.of_person(person, now).state == "scheduled"
    assert publishing.of_person(person, datetime(2026, 12, 10, 8, 0)).state == "live"
    publishing.publish_person(db, person, {"action": "unpublish"}, now=now)
    assert person.profile_status == "draft" and person.published_from is None
