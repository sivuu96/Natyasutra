"""The asset audit classifies each stored picture, video and text image the way the site API shows it.

Uses a small SQLite database with the tables it reads. Run from src/:  pytest db/tests -q
"""

import sys
from pathlib import Path

from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.audit_assets import (  # noqa: E402
    audit, classify_picture, classify_text_image, classify_video, find_text_images,
)


def test_picture_links_and_keys():
    assert classify_picture("https://cdn.example.com/a.jpg")[0] == "ok"
    assert classify_picture("http://example.com/a.jpg")[0] == "insecure"
    assert classify_picture("legacy/gallery/a.jpg")[0] == "ok"
    assert classify_picture("uploads/2026/a.webp")[0] == "ok"
    assert classify_picture("site/logo.svg")[0] == "ok"
    assert classify_picture("transfer/a.jpg")[0] == "outside_cdn"
    # spaces and accents are allowed in keys (the site URL-encodes them)
    assert classify_picture("legacy/gallery/my photo.jpg")[0] == "ok"
    assert classify_picture("legacy/gallery/café.jpg")[0] == "ok"
    assert classify_picture("/legacy/a.jpg")[0] == "bad_key"
    assert classify_picture("legacy/../secret.jpg")[0] == "bad_key"
    assert classify_picture("legacy/a?b.jpg")[0] == "bad_key"
    assert classify_picture("legacy/a\\b.jpg")[0] == "bad_key"
    assert classify_picture("legacy/a.jpg ")[0] == "bad_key"
    assert classify_picture("legacy//a.jpg")[0] == "bad_key"
    assert classify_picture("")[0] == "empty"


def test_video_links():
    assert classify_video("youtube", "dQw4w9WgXcQ", None) == ("ok", "youtube")
    assert classify_video("youtube", "not-an-id", None)[0] == "no_link"
    assert classify_video("vimeo", "12345", None) == ("ok", "vimeo")
    assert classify_video("vimeo", "abc", None)[0] == "no_link"
    assert classify_video("other", "https://example.com/v.mp4", None)[0] == "ok"
    assert classify_video("upload", "", "legacy/video/a.mp4")[0] == "uploaded_video"
    assert classify_video("upload", None, None)[0] == "no_link"
    assert classify_video("youtube", None, None)[0] == "no_link"


def test_text_images():
    html = '<p><img src="legacy/article/a.jpg" alt=""> and <IMG SRC="x"> <img src="/legacy/b.jpg"></p>'
    assert find_text_images('<img src="legacy/article/a.jpg">') == ["legacy/article/a.jpg"]
    assert find_text_images("![alt](https://example.com/p.png)") == ["https://example.com/p.png"]
    assert find_text_images(html) == ["legacy/article/a.jpg", "x", "/legacy/b.jpg"]
    assert classify_text_image("/legacy/b.jpg") == ("ok", "site path")
    assert classify_text_image("transfer/x.jpg")[0] == "outside_cdn"


def make_db():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        for ddl in [
            "CREATE TABLE dim_category (id INTEGER PRIMARY KEY, share_image_key TEXT)",
            "CREATE TABLE cnt_article (id INTEGER PRIMARY KEY, clipping_key TEXT)",
            "CREATE TABLE cnt_media (item_id INTEGER PRIMARY KEY, media_type TEXT, source TEXT, "
            "external_ref TEXT, storage_key TEXT, alt_text TEXT)",
            "CREATE TABLE cnt_content_section (id INTEGER PRIMARY KEY, html_text TEXT, markdown_text TEXT)",
        ]:
            conn.execute(text(ddl))
        conn.execute(text("INSERT INTO dim_category VALUES (1, 'legacy/category/a.jpg'), (2, 'transfer/b.jpg')"))
        conn.execute(text("INSERT INTO cnt_article VALUES (1, 'legacy/article/clip.pdf')"))
        conn.execute(text("""INSERT INTO cnt_media VALUES
            (1, 'video', 'youtube', 'dQw4w9WgXcQ', NULL, NULL),
            (2, 'video', 'upload', NULL, 'legacy/video/a.mp4', NULL),
            (3, 'audio', 'upload', NULL, 'legacy/audio/track.mp3', NULL),
            (4, 'image', 'upload', NULL, 'legacy/gallery/../bad.jpg', NULL),
            (5, 'image', 'upload', NULL, NULL, NULL)"""))
        conn.execute(text("INSERT INTO cnt_content_section VALUES "
                          "(1, '<img src=\"legacy/article/inline.jpg\">', '![x](transfer/z.png)')"))
    return engine


def test_audit_classifies_each_reference():
    report = audit(make_db())
    got = {(f.table, f.column, f.row, f.status) for f in report.problems}
    assert ("dim_category", "share_image_key", "id=2", "outside_cdn") in got
    assert ("cnt_media", "external_ref", "item_id=2", "uploaded_video") in got
    assert ("cnt_media", "storage_key", "item_id=4", "bad_key") in got
    assert ("cnt_media", "storage_key", "item_id=5", "empty") in got
    assert ("cnt_content_section", "markdown_text <img>", "id=1", "outside_cdn") in got
    # not shown on the site: a problem list entry is not made for these (they are "not_served")
    assert not any(f.row == "item_id=3" for f in report.problems)
    assert ("cnt_article", "clipping_key", "id=1") not in {(f.table, f.column, f.row) for f in report.problems}
    statuses = {(f.table, f.row, f.status) for f in report.problems}
    assert ("cnt_media", "item_id=3", "not_served") not in statuses
    # the audio row is still counted, as not served
    assert report.counts[("cnt_media.storage_key", "not_served")] == 1
    assert report.counts[("cnt_article.clipping_key", "not_served")] == 1
    # the good youtube video and the good category picture are counted ok, not reported
    assert report.counts[("cnt_media.external_ref", "ok")] == 1
    assert report.counts[("dim_category.share_image_key", "ok")] == 1


def test_audit_does_not_write():
    engine = make_db()
    audit(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM cnt_media")).scalar() == 5
        assert conn.execute(text("SELECT share_image_key FROM dim_category WHERE id=2")).scalar() == "transfer/b.jpg"
