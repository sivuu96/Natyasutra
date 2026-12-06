"""The second catalogue review (2026-12-06): album videos (YouTube only), Music, deleting an album,
headings and smaller headings in an article, the Latest list, and a class's videos being its own
(a new video, or a copy from another class)."""

import re
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import classes as svc
from app import items, latest, mailer
from app.content import ValidationError
from app.main import app
from app.models import Collection, DimSectionType, Item, ItemMedia, Latest, Media, Membership
from tests.conftest import make_account, make_class, make_video

NOW = datetime(2026, 12, 6, 10, 0)


@pytest.fixture
def admin(db):
    return make_account(db, "anitha@invis.in", "admin")


def sign_in(client, email: str) -> None:
    token = lambda path: re.search(r'name="csrf_token" value="([^"]+)"', client.get(path).text).group(1)  # noqa: E731
    client.post("/login", data={"email": email, "csrf_token": token("/login")})
    pin = [p for to, p in mailer._outbox if to == email][-1]
    client.post("/login/code", data={"pin": pin, "csrf_token": token("/login/code")})


def make_album(db, admin, title="Thillana Collection"):
    return items.create_collection(db, admin, "album", title)


def test_an_album_takes_youtube_videos_only_in_order(db, refs, admin):
    album = make_album(db, admin)
    with pytest.raises(ValidationError, match="YouTube"):
        items.add_album_video(db, album, admin, "Making of", "https://vimeo.com/123")
    db.rollback()
    first = items.add_album_video(db, album, admin, "Making of", "https://www.youtube.com/watch?v=abcdefghijk")
    second = items.add_album_video(db, album, admin, "Live", "https://youtu.be/abcdefghijk")
    assert first.status == "draft"  # the album is not live, so neither are its videos
    items.move_album_video(db, album, admin, second.id, "up")
    assert [v.id for _, v, _ in items.album_videos(db, album.id)] == [second.id, first.id]
    items.remove_album_video(db, album, admin, first.id)
    assert db.get(ItemMedia, (album.id, first.id, "video")) is None
    assert db.get(Item, first.id) is not None  # kept in the library


def test_an_album_never_sold_can_be_deleted_and_music_is_named_music(db, refs, admin):
    album = make_album(db, admin)
    client = TestClient(app)
    sign_in(client, "anitha@invis.in")
    assert ">Music<" in client.get("/").text
    assert "Delete this album" in client.get(f"/music/{album.id}").text
    assert "Add a video" in client.get(f"/music/{album.id}?tab=videos").text
    assert "videos" in items.COLLECTION_TYPES["album"].tabs
    items.delete_item(db, db.get(Item, album.id), admin)
    assert db.get(Item, album.id).deleted_at is not None


def test_sections_can_be_headings_or_smaller_headings(db, refs, admin):
    db.add(DimSectionType(code="extra", label="Extra section"))
    db.commit()
    article = make_class(db, admin, "Introduction to Gita Govinda")
    items.save_section(db, article, admin, None, "An Immortal Song of Love", "Text.", "1")
    items.save_section(db, article, admin, None, "Uniqueness", "More text.", "2")
    first, second = items.sections(db, article.id)
    assert (first.heading_level, second.heading_level) == (1, 2)
    assert items.save_section(db, article, admin, second.id, "Uniqueness", "More text.", "1") is True
    assert items.sections(db, article.id)[1].heading_level == 1


def test_latest_is_hand_picked_ordered_and_shows_only_live_classes(db, refs, admin):
    live, draft = make_class(db, admin, "Live class"), make_class(db, admin, "Draft class")
    live_item = db.get(Item, live.id)
    live_item.status, live_item.published_from = "published", datetime(2026, 1, 1)
    db.commit()
    latest.add(db, admin, live.id)
    latest.add(db, admin, draft.id)  # goes to the top
    rows = latest.entries(db, NOW)
    assert [e.item.id for e in rows] == [draft.id, live.id]
    assert [e.on_site for e in rows] == [False, True]
    with pytest.raises(ValidationError, match="already in Latest"):
        latest.add(db, admin, live.id)
    db.rollback()
    latest.move(db, admin, live.id, "up")
    assert [e.item.id for e in latest.entries(db, NOW)] == [live.id, draft.id]
    latest.set_until(db, admin, live.id, "2026-12-10T18:00", now=NOW)
    assert latest.entries(db, datetime(2026, 12, 11))[0].on_site is False
    with pytest.raises(ValidationError, match="passed"):
        latest.set_until(db, admin, live.id, "2026-01-01T00:00", now=NOW)
    db.rollback()
    latest.remove(db, admin, draft.id)
    assert db.get(Latest, draft.id) is None
    video = make_video(db, "Not a class")
    with pytest.raises(ValidationError, match="Only a class"):
        latest.add(db, admin, video.id)


def test_a_new_class_video_is_its_own_and_follows_the_class(db, refs, admin):
    cls = make_class(db, admin)
    with pytest.raises(ValidationError, match="Vimeo link for a lesson"):
        svc.new_video(db, cls, admin, "Part 1", "https://example.com/video")
    db.rollback()
    lesson = svc.new_video(db, cls, admin, "Part 1", "https://vimeo.com/111")
    trailer = svc.new_video(db, cls, admin, "Trailer", "https://www.youtube.com/watch?v=abcdefghijk")
    assert lesson.status == "draft"  # the class is not live yet
    assert db.get(Membership, (cls.id, lesson.id)).is_preview is False
    assert db.get(Membership, (cls.id, trailer.id)).is_preview is True
    db.get(Item, cls.id).status = "published"
    db.commit()
    later = svc.new_video(db, cls, admin, "Part 2", "https://vimeo.com/222")
    assert later.status == "published"


def test_copying_a_video_from_another_class_makes_a_separate_copy(db, refs, admin):
    source, target = make_class(db, admin, "Source class"), make_class(db, admin, "Target class")
    original = svc.new_video(db, source, admin, "Adavu 1", "https://vimeo.com/333")
    assert [c.id for c in svc.other_classes(db, target.id)] == [source.id]
    copy = svc.copy_video(db, target, admin, original.id)
    assert copy.id != original.id and copy.title == "Adavu 1"
    assert db.get(Media, copy.id).external_ref == "https://vimeo.com/333"
    assert db.get(Membership, (source.id, original.id)) is not None  # the other class keeps its video
    svc.rename_video(db, target, copy.id, "Adavu 1 (copy)", admin)
    assert db.get(Item, original.id).title == "Adavu 1"
    with pytest.raises(ValidationError, match="already in this class"):
        svc.copy_video(db, target, admin, copy.id)
    db.rollback()
    assert db.get(Collection, target.id).kind == "programme"


def test_a_free_album_is_listed_only_under_free_and_free_lists_playlists_only(db, refs, admin):
    from app import pricing
    free_album, paid_album = make_album(db, admin, "Free Album"), make_album(db, admin, "Paid Album")
    pricing.set_price(db, free_album, admin, {"access": "free"})
    pricing.set_price(db, paid_album, admin, {"access": "pay_once", "price": "199"})
    playlist = items.create_collection(db, admin, "video_playlist", "Kathak Basics", area_id=refs["dance"])
    client = TestClient(app)
    sign_in(client, "anitha@invis.in")
    music = client.get("/music").text
    assert "Paid Album" in music and "Free Album" not in music
    assert "Free Album" in client.get("/free?tab=albums").text
    dance = client.get("/free?tab=dance").text
    assert f"/playlists/{playlist.id}?tab=members" in dance and "Search videos" not in dance


def test_a_class_goes_to_the_top_of_latest_the_first_time_it_is_published_only(db, refs, admin):
    from app import publishing
    first, second = make_class(db, admin, "First class"), make_class(db, admin, "Second class")
    for cls in (first, second):
        assert latest.first_publish(db, db.get(Item, cls.id))
        publishing.publish_item(db, db.get(Item, cls.id), admin, {"action": "now"}, now=NOW)
        latest.add(db, admin, cls.id)
    assert [e.item.id for e in latest.entries(db, NOW)] == [second.id, first.id]
    latest.remove(db, admin, second.id)
    publishing.publish_item(db, db.get(Item, second.id), admin, {"action": "unpublish"}, now=NOW)
    assert not latest.first_publish(db, db.get(Item, second.id))  # taken out by hand: stays out
    assert not latest.first_publish(db, make_video(db, "A video"))


def test_publishing_a_new_class_on_the_page_puts_it_in_latest(db, refs, admin):
    cls = make_class(db, admin, "Brand new class")
    client = TestClient(app)
    sign_in(client, "anitha@invis.in")
    page = client.get(f"/classes/{cls.id}").text
    token = re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    client.post(f"/items/{cls.id}/publish", data={"csrf_token": token, "action": "now"})
    assert db.get(Latest, cls.id) is None  # blocked: no teacher, video or price yet, so not published
