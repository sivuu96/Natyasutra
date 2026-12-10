"""Classes, albums and playlists share one set of list code (app/items.py): adding, moving and removing
videos, tracks and audio, and making a new one that is live with what it is in. Each keeps its own wording."""

import pytest

from app import classes as svc
from app import items
from app.content import ValidationError
from app.models import ContentChange, Item, Media
from tests.conftest import make_account, make_video


@pytest.fixture
def admin(db):
    return make_account(db, "anitha@invis.in", "admin")


def history(db, item_id):
    return [{k: [c.before_json[k], c.after_json[k]] for k in c.after_json}
            for c in db.query(ContentChange).filter_by(item_id=item_id).order_by(ContentChange.id)]


def test_a_long_class_title_gives_a_web_address_that_fits(db, refs, admin):
    long = svc.create_class(db, admin, "Varnam " * 36, area_id=refs["dance"])  # 252 characters
    assert len(long.slug) <= 180 and long.slug.startswith("varnam-varnam")
    other_script = svc.create_class(db, admin, "മോഹിനിയാട്ടം", area_id=refs["dance"])
    assert other_script.slug == "class"
    assert svc.create_class(db, admin, "മോഹിനിയാട്ടം", area_id=refs["dance"]).slug == "class-2"


def test_class_audio_is_made_live_with_its_class_and_kept_in_order(db, refs, admin):
    cls = svc.create_class(db, admin, "Kathak basics", area_id=refs["dance"])
    first = svc.new_audio(db, cls, admin, "Tatkar practice", "https://files.example.org/tatkar.mp3")
    assert first.status == "draft" and first.published_from is None  # the class isn't live
    cls.status = "published"
    db.commit()
    second = svc.new_audio(db, cls, admin, "Chakkar count", "https://files.example.org/chakkar.mp3")
    assert second.status == "published" and second.published_from is not None
    assert db.get(Media, second.id).media_type == "audio"
    svc.move_audio(db, cls, second.id, "up", admin)
    assert [a.id for _, a, _ in svc.class_audio(db, cls.id)] == [second.id, first.id]
    svc.remove_audio(db, cls, second.id, admin)
    assert [a.id for _, a, _ in svc.class_audio(db, cls.id)] == [first.id]
    with pytest.raises(ValidationError, match="That audio is not in this class."):
        svc.remove_audio(db, cls, second.id, admin)
    changes = history(db, cls.id)
    assert {"audio order": [2, 1]} in changes and {"audio": ["Chakkar count", None]} in changes


def test_class_videos_keep_their_own_wording(db, refs, admin):
    cls = svc.create_class(db, admin, "Odissi basics", area_id=refs["dance"])
    a, b = make_video(db, "Pallavi one"), make_video(db, "Pallavi two")
    svc.add_video(db, cls, a.id, admin)
    svc.add_video(db, cls, b.id, admin)
    svc.move_video(db, cls, b.id, "up", admin)
    assert [v.id for v in svc.live_videos(db, cls.id)] == [b.id, a.id]
    with pytest.raises(ValidationError, match="That video is not in this class."):
        svc.move_video(db, cls, 999999, "up", admin)
    db.rollback()
    svc.remove_video(db, cls, b.id, admin)
    assert [v.id for v in svc.live_videos(db, cls.id)] == [a.id]
    changes = history(db, cls.id)
    assert {"lesson order": [2, 1]} in changes and {"videos": ["Pallavi two", None]} in changes


def test_album_tracks_move_and_go(db, refs, admin):
    album = items.create_collection(db, admin, "album", "Thillanas")
    one = items.new_member(db, album, admin, "Thillana in Hindolam", "https://files.example.org/1.mp3")
    two = items.new_member(db, album, admin, "Thillana in Kadanakuthuhalam", "https://files.example.org/2.mp3")
    items.move_member(db, album, admin, two.id, "up")
    assert [m.id for _, m, _ in items.members(db, album.id)] == [two.id, one.id]
    items.remove_member(db, album, admin, two.id)
    assert [m.id for _, m, _ in items.members(db, album.id)] == [one.id]
    with pytest.raises(ValidationError, match="That is not in here."):
        items.remove_member(db, album, admin, two.id)
    db.rollback()
    assert db.get(Item, two.id).deleted_at is None  # taking it off the album doesn't delete the track
    changes = history(db, album.id)
    assert {"order": [2, 1]} in changes and {"members": ["Thillana in Kadanakuthuhalam", None]} in changes


def test_lessons_and_trailers_move_each_in_their_own_list(db, refs, admin):
    from app.models import Media
    cls = svc.create_class(db, admin, "Kuchipudi basics", area_id=refs["dance"])
    l1, t1, l2, t2 = (make_video(db, n) for n in ("Lesson one", "Trailer one", "Lesson two", "Trailer two"))
    for v in (t1, t2):
        db.get(Media, v.id).source = "youtube"
    db.commit()
    for v in (l1, t1, l2, t2):
        svc.add_video(db, cls, v.id, admin)
    svc.move_video(db, cls, l2.id, "up", admin)  # past the trailer, to the top of the lessons
    assert [v.id for v in svc.live_videos(db, cls.id)] == [l2.id, t1.id, l1.id, t2.id]
    svc.move_video(db, cls, t2.id, "1", admin)  # dragged to the first place among the trailers
    assert [v.id for v in svc.live_videos(db, cls.id)] == [l2.id, t2.id, l1.id, t1.id]
    svc.move_video(db, cls, l2.id, "up", admin)  # already first among the lessons: nothing moves
    assert [v.id for v in svc.live_videos(db, cls.id)] == [l2.id, t2.id, l1.id, t1.id]
