"""The ninth review (2026-12-11): a class's practice audio off its Images tab, Latest for dance classes
only, tags and the share picture in the "Search engines and sharing" box, programme tags, no web address
column on Programmes, and People after the class sections in the sidebar."""

import re
from pathlib import Path

import pytest

from app import artforms, items, latest
from app.content import ValidationError
from app.models import Collection, DimLevel, Item, ItemMedia, Latest, LevelTag, Media
from tests.conftest import make_class
from tests.test_review3 import admin, client, csrf  # noqa: F401 (admin and client are fixtures)
from tests.test_review12 import _kathak

DDL = Path(__file__).resolve().parents[2] / "db" / "ddl"


def _seo_box(html: str) -> str:
    return html[html.index('<fieldset class="seo">'):html.index("</fieldset>", html.index('<fieldset class="seo">'))]


# ---------- 1. practice audio is on the Audio tab, not Images ----------

def test_a_class_images_tab_does_not_list_its_practice_audio(db, refs, admin, client):
    cls = make_class(db, admin, "Kathak Basics")
    for role, kind, title in (("audio", "audio", "Tatkar practice"), ("cover", "photo", "Kathak cover")):
        media = Item(kind="media", slug=title.lower().replace(" ", "-"), title=title, status="published",
                     visibility="public")
        db.add(media)
        db.flush()
        db.add(Media(item_id=media.id, media_type=kind, source="external", external_ref=f"https://x.example/{role}"))
        db.add(ItemMedia(item_id=cls.id, media_id=media.id, role=role, display_order=1))
    db.commit()
    assert [m.title for _, m, _ in items.images(db, cls.id)] == ["Kathak cover"]
    page = client.get(f"/classes/{cls.id}?tab=images").text
    assert "Kathak cover" in page and "Tatkar practice" not in page and "Audio file" not in page


# ---------- 2. Latest: dance classes only, and the filter lists what the site shows ----------

def test_only_dance_classes_have_the_latest_box_and_the_filter_lists_the_newest_shown(db, refs, admin, client):
    dance = make_class(db, admin, "Kathak Basics")
    workshop = make_class(db, admin, "Kathak Workshop")
    db.get(Collection, dance.id).area_id = refs["dance"]
    db.get(Collection, workshop.id).area_id = refs["dance"]
    db.get(Collection, workshop.id).format = "workshop"
    db.commit()
    assert "Show in Latest" in client.get(f"/classes/{dance.id}").text
    assert "Show in Latest" not in client.get(f"/classes/{workshop.id}").text
    with pytest.raises(ValidationError, match="Only dance classes"):
        latest.set_shown(db, admin, db.get(Item, workshop.id), True)

    # a new workshop with the box ticked is simply not put in Latest
    form = client.get("/classes/new?area=dance&format=workshop").text
    made = client.post("/classes/new", data={"csrf_token": csrf(form), "title": "Odissi Workshop",
                                             "area_id": str(refs["dance"]), "format": "workshop",
                                             "latest_box": "1", "show_in_latest": "1"}, follow_redirects=False)
    new_id = int(re.search(r"/classes/(\d+)", made.headers["location"]).group(1))
    assert db.get(Latest, new_id) is None

    # ticked, then made a workshop: it stays ticked but is not shown, and says why
    latest.set_shown(db, admin, db.get(Item, dance.id), True)
    db.get(Collection, dance.id).format = "workshop"
    db.commit()
    entry = next(e for e in latest.entries(db) if e.item.id == dance.id)
    assert not entry.on_site and entry.why_not == "Only dance classes show in Latest"

    # the filter lists only the newest few that the site shows
    shown = []
    for n in range(5):
        cls = make_class(db, admin, f"Live Class {n}")
        db.get(Collection, cls.id).area_id = refs["dance"]
        db.get(Item, cls.id).status = "published"
        db.commit()
        latest.set_shown(db, admin, db.get(Item, cls.id), True)
        shown.append(cls.title)
    listed = client.get("/classes/section/dance?latest=1").text
    assert [t for t in shown if t in listed] == shown[2:]  # the newest 3


def test_the_045_file_unticks_everything_but_dance_classes():
    sql = (DDL / "045_drop_latest_not_dance_classes.sql").read_text(encoding="utf-8")
    assert "c.format <> 'class'" in sql and "a.code <> 'dance'" in sql and sql.count("DELETE") == 2


# ---------- 3. tags and the share picture in the search engines box ----------

def test_an_art_form_sets_its_share_picture_and_tags_in_the_search_engines_box(db, refs, admin, client):
    kathak = _kathak(db, refs)
    page_item = artforms.make_page(db, admin, kathak)
    html = client.get(f"/art-forms/{kathak.id}").text
    box = _seo_box(html)
    assert 'name="tags"' in box and 'name="share_image_key"' in box and "Pictures tab" not in html
    data = {"csrf_token": csrf(html), "label": "Kathak", "slug": "kathak", "short_description": "", "description": "",
            "meta_title": "", "meta_description": "", "sort_order": "0", "is_active": "1",
            "tags": "Kathak, Lucknow Gharana", "share_image_key": "https://img.example/kathak-share.jpg"}
    client.post(f"/art-forms/{kathak.id}", data=data)
    db.expire_all()
    assert items.share_picture(db, page_item.id) == "https://img.example/kathak-share.jpg"
    assert items.tags_text(db, page_item.id) == "Kathak, Lucknow Gharana"
    assert "kathak-share.jpg" in _seo_box(client.get(f"/art-forms/{kathak.id}").text)
    assert "Social share" in client.get(f"/art-forms/{kathak.id}?tab=images").text  # the same picture
    assert "Nothing was changed" in client.post(f"/art-forms/{kathak.id}", data=data).text
    bad = client.post(f"/art-forms/{kathak.id}", data={**data, "share_image_key": "picture.jpg"}).text
    assert "must be a link" in bad
    client.post(f"/art-forms/{kathak.id}", data={**data, "share_image_key": ""})
    db.expire_all()
    assert items.share_picture(db, page_item.id) is None
    assert not db.query(ItemMedia).filter_by(item_id=page_item.id, role="share").count()


def test_a_class_keeps_its_tags_inside_the_search_engines_box(db, refs, admin, client):
    cls = make_class(db, admin, "Kathak Basics")
    box = _seo_box(client.get(f"/classes/{cls.id}?tab=more").text)
    assert 'name="meta_title"' in box and 'name="tags"' in box and "Images tab" in box


# ---------- 4. programmes: tags, no web address column ----------

def test_a_programme_has_tags_and_the_list_has_no_web_address(db, refs, admin, client):
    level = db.get(DimLevel, refs["level"])
    html = client.get(f"/programmes/{level.id}").text
    assert 'name="tags"' in _seo_box(html)
    data = {"csrf_token": csrf(html), "label": level.label, "slug": "beginners-course", "sort_order": "1",
            "is_active": "1", "description": "", "meta_title": "", "meta_description": "", "share_image_key": "",
            "tags": "beginners dance lessons, Beginners dance lessons, dance basics"}
    client.post(f"/programmes/{level.id}", data=data)
    assert artforms.programme_tags(db, level.id) == "beginners dance lessons, dance basics"
    assert "dance basics" in _seo_box(client.get(f"/programmes/{level.id}").text)
    client.post(f"/programmes/{level.id}", data={**data, "tags": ""})
    assert db.query(LevelTag).filter_by(level_id=level.id).count() == 0
    listing = client.get("/programmes").text
    assert re.findall(r"<th>([^<]*)</th>", listing) == ["Order", "Programme", "Live classes"]


def test_the_044_file_tags_programmes_and_sets_their_share_pictures_once():
    sql = (DDL / "044_programme_tags.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE dim_level_tag" in sql
    assert sql.count("INSERT INTO dim_level_tag") == 9 and "NOT EXISTS" in sql
    assert "'legacy/level/beginners.jpg'" in sql and "share_image_key IS NULL" in sql


# ---------- 5. People after the class sections ----------

def test_people_comes_right_after_the_class_sections_and_stays_open(db, refs, admin, client):
    html = client.get("/").text
    nav = html[html.index('<nav class="sidebar"'):]
    groups = re.findall(r'<summary class="nav-group">([^<]+)</summary>', nav)
    assert groups.index("People") == groups.index("Music") + 1
    assert re.search(r'data-group="People"\s+open data-main', nav)
