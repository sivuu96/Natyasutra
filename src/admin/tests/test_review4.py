"""The fourth review (2026-12-07): NatyaSutra is first Dance and Music. Home leads with their numbers,
the sidebar is grouped Dance / Music / Gallery with sub-menus (Art forms and Programmes under Dance
classes, Categories under Albums), music categories get their own page, and Galleries become the Photo
gallery and the Video gallery, each made of sections of photos or videos with a title and a description."""

import re

import pytest
from fastapi.testclient import TestClient

from app import galleries, mailer, musiccats
from app.content import ValidationError
from app.main import app
from app.models import (Collection, DimCategory, DimClassArea, Item, ItemCategory, ItemMedia, Media, Membership)
from tests.conftest import make_account, make_class, make_collection, make_video

AUDIO_ROLE = "audio"


@pytest.fixture
def admin(db):
    return make_account(db, "anitha@invis.in", "admin")


@pytest.fixture
def client(db, refs, admin):
    client = TestClient(app)
    client.post("/login", data={"email": "anitha@invis.in", "csrf_token": csrf(client.get("/login").text)})
    pin = [p for to, p in mailer._outbox if to == "anitha@invis.in"][-1]
    client.post("/login/code", data={"pin": pin, "csrf_token": csrf(client.get("/login/code").text)})
    return client


def csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def live(db, item, area=None, fmt="class"):
    item = db.get(Item, item.id)
    item.status = "published"
    if area is not None:
        collection = db.get(Collection, item.id)
        collection.area_id, collection.format = area, fmt
    db.commit()
    return item


def add_media(db, collection, media_type, title, status="published"):
    member = Item(kind="media", slug=f"{title.lower().replace(' ', '-')}-{collection.id}", title=title, status=status,
                  visibility="public")
    db.add(member)
    db.flush()
    db.add(Media(item_id=member.id, media_type=media_type, source="external", external_ref="https://x.example/f"))
    db.add(Membership(collection_item_id=collection.id, item_id=member.id, display_order=member.id))
    db.commit()
    return member


# ---------- 1. Home leads with Dance and Music ----------

def test_home_shows_live_dance_classes_videos_audios_and_music_albums_tracks(db, refs, admin, client):
    kathak = live(db, make_class(db, admin, "Kathak Basics"), refs["dance"])
    live(db, make_class(db, admin, "Navarasa Workshop"), refs["dance"], "workshop")
    db.get(Collection, make_class(db, admin, "Odissi Draft").id).area_id = refs["dance"]
    db.commit()
    for n in range(3):
        add_media(db, kathak, "video", f"Lesson {n}")
    audio = make_video(db, "Practice audio")
    db.add(ItemMedia(item_id=kathak.id, media_id=audio.id, role=AUDIO_ROLE, display_order=1))
    album = live(db, make_collection(db, admin, "album", "Veena Melodies"))
    for n in range(4):
        add_media(db, album, "track", f"Track {n}")
    make_collection(db, admin, "album", "Draft Album")

    home = client.get("/").text
    dance = home[home.index('id="p-dance"'):home.index('id="p-music"')]
    music = home[home.index('id="p-music"'):]
    def numbers(part):
        return re.findall(r"<strong>([\d,]+)</strong><span>([^<]+)</span>", part)
    assert numbers(dance) == [("1", "classes"), ("3", "videos"), ("1", "practice audios")]
    assert "1 live workshop" in dance and "1 not live yet" in dance
    assert numbers(music)[:2] == [("1", "albums"), ("4", "tracks")]
    assert "1 album not live yet" in music
    assert home.index('id="p-dance"') < home.index("Needs you today")


# ---------- 2. the sidebar: Dance, Music, Gallery, with sub-menus ----------

def sidebar(client, path):
    html = client.get(path).text
    return html[html.index('<nav class="sidebar"'):html.index("</nav>", html.index('<nav class="sidebar"'))]


def test_the_sidebar_groups_dance_music_and_gallery_and_opens_the_part_you_are_in(db, refs, admin, client):
    home = sidebar(client, "/")
    groups = re.findall(r'<summary class="nav-group">([^<]+)</summary>', home)
    assert groups[:5] == ["Dance", "Music", "People", "Free", "Gallery"]  # People after the classes (ninth review)
    assert 'href="/photo-gallery"' in home and 'href="/video-gallery"' in home
    assert 'href="/art-forms"' not in home and 'href="/music/categories"' not in home  # shut until you are in them

    dance = sidebar(client, "/classes/section/dance")
    assert 'href="/art-forms"' in dance and 'href="/programmes"' in dance and 'href="/music/categories"' not in dance
    art = sidebar(client, "/art-forms")
    assert re.search(r'href="/art-forms" class="current"', art)
    assert re.search(r'href="/classes/section/dance" class="parent-here"', art)
    music = sidebar(client, "/music")
    assert 'href="/music/categories"' in music and 'href="/art-forms"' not in music

    # main groups are open; another group opens only when you are in it
    assert re.search(r'data-group="Sales"\s*>', home)
    assert re.search(r'data-group="Sales"\s+open data-here', sidebar(client, "/orders"))
    assert re.search(r'data-group="Dance"\s+open data-main', home)


def test_another_class_section_gets_a_group_of_its_own(db, refs, admin, client):
    db.add(DimClassArea(code="culture", label="Beyond Dance", short_label="Beyond Dance", category_domain="culture",
                        category_label="Topic", sort_order=3))
    db.commit()
    nav = sidebar(client, "/")
    groups = re.findall(r'<summary class="nav-group">([^<]+)</summary>', nav)
    assert groups[:6] == ["Dance", "Music", "Beyond Dance", "People", "Free", "Gallery"]
    assert re.search(r'data-group="Beyond Dance"\s+open data-main', nav)  # a main part: always open
    assert 'href="/classes/section/culture"' in nav
    db.get(DimClassArea, refs["music"]).is_active = False
    db.commit()
    assert "Music classes" not in sidebar(client, "/")  # a section switched off is not listed


# ---------- 2b. music categories, grouped ----------

def test_music_categories_are_a_grouped_tree_with_addresses_and_seo(db, refs, admin, client):
    classical = musiccats.create(db, admin, "Classical")
    veena = musiccats.create(db, admin, "Veena Recital", str(classical.id))
    album = live(db, make_collection(db, admin, "album", "Veena Melodies"))
    db.add(ItemCategory(item_id=album.id, category_id=veena.id, is_primary=True))
    db.commit()

    page = client.get("/music/categories").text
    assert page.index("Classical") < page.index("Veena Recital") and "<td>1</td>" in page
    with pytest.raises(ValidationError, match="already there"):
        musiccats.create(db, admin, "veena recital", str(classical.id))
    language = musiccats.create(db, admin, "Language")
    with pytest.raises(ValidationError, match="inside it"):  # a group can't go inside another
        musiccats.save(db, admin, classical, {"label": "Classical", "parent_id": str(language.id)})
    with pytest.raises(ValidationError, match="from the list"):  # nor inside a category that is not a group
        musiccats.save(db, admin, language, {"label": "Language", "parent_id": str(veena.id)})

    token = csrf(client.get(f"/music/categories/{veena.id}").text)
    client.post(f"/music/categories/{veena.id}", data={
        "csrf_token": token, "label": "Veena Recital", "parent_id": str(classical.id), "slug": "Veena!",
        "meta_title": "Veena recitals", "meta_description": "Listen to veena.", "share_image_key": "https://x.example/v.jpg",
        "sort_order": "2", "is_active": "1"})
    db.expire_all()
    veena = db.get(DimCategory, veena.id)
    assert (veena.slug, veena.meta_title, veena.share_image_key) == ("veena", "Veena recitals", "https://x.example/v.jpg")
    assert "Veena Melodies" in client.get(f"/music/categories/{veena.id}").text
    other = musiccats.create(db, admin, "Flute Recital", str(classical.id))
    with pytest.raises(ValidationError, match="already uses that web address"):
        musiccats.save(db, admin, other, {"label": "Flute Recital", "parent_id": str(classical.id), "slug": "veena"})
    assert client.get("/music/12345").status_code == 404  # an album's page still opens by number


# ---------- 3. the Photo gallery and the Video gallery ----------

def test_a_gallery_is_sections_in_order_and_a_new_one_goes_to_the_top(db, refs, admin, client):
    token = csrf(client.get("/photo-gallery").text)
    for title in ("Dance Day 2025", "Dance Day 2026"):
        client.post("/photo-gallery/new", data={"csrf_token": token, "title": title})
    page = client.get("/photo-gallery").text
    assert page.index("Dance Day 2026") < page.index("Dance Day 2025")
    assert "Dance Day" not in client.get("/video-gallery").text  # each gallery lists its own sections

    older = db.execute(Item.__table__.select().where(Item.title == "Dance Day 2025")).first()
    client.post(f"/gallery-sections/{older.id}/move", data={"csrf_token": token, "direction": "up"})
    page = client.get("/photo-gallery").text
    assert page.index("Dance Day 2025") < page.index("Dance Day 2026")
    assert client.get("/galleries", follow_redirects=False).headers["location"] == "/photo-gallery"
    assert client.get(f"/galleries/{older.id}", follow_redirects=False).headers["location"] == f"/photo-gallery/{older.id}"


def test_photos_have_a_title_and_description_and_a_section_needs_one_to_go_live(db, refs, admin):
    section = galleries.create_section(db, admin, "photo_gallery", "Kerala Folk Art Forms")
    with pytest.raises(ValidationError, match="https://"):
        galleries.add(db, admin, section, "http://x.example/a.jpg", "Theyyam", "")
    photo = galleries.add(db, admin, section, "https://x.example/theyyam.jpg", "Theyyam", "A ritual art form.")
    media = db.get(Media, photo.id)
    assert (photo.title, photo.short_description, media.media_type, media.alt_text, photo.status) == (
        "Theyyam", "A ritual art form.", "photo", "Theyyam", "draft")
    galleries.update(db, admin, section, photo.id, "Theyyam of Kannur", "Ritual dance.", "https://x.example/t2.jpg")
    db.expire_all()
    assert (db.get(Item, photo.id).title, db.get(Media, photo.id).alt_text, db.get(Media, photo.id).external_ref) == (
        "Theyyam of Kannur", "Theyyam of Kannur", "https://x.example/t2.jpg")

    from app.routes.item_tabs import publish_blockers, videos_not_live
    empty = galleries.create_section(db, admin, "photo_gallery", "Empty")
    assert publish_blockers(db, empty) == ["a photo"] and publish_blockers(db, section) == []
    assert [m.id for m in videos_not_live(db, section)] == [photo.id]  # published with the section


def test_a_video_is_a_youtube_link_or_an_instagram_reel(db, refs, admin, client):
    section = galleries.create_section(db, admin, "video_gallery", "First Anniversary")
    yt = galleries.add(db, admin, section, "https://www.youtube.com/watch?v=VzA_06FWwZI", "Life and Kathak", "")
    reel = galleries.add(db, admin, section, "https://www.instagram.com/reel/DQgT3JwDtVr/", "Mudras", "Hand gestures")
    assert (db.get(Media, yt.id).source, db.get(Media, reel.id).source) == ("youtube", "instagram")
    with pytest.raises(ValidationError, match="YouTube link .* or an Instagram reel"):
        galleries.add(db, admin, section, "https://vimeo.com/123", "Paid lesson", "")

    page = client.get(f"/video-gallery/{section.id}?tab=members").text
    assert "i.ytimg.com/vi/VzA_06FWwZI" in page and "Instagram reel" in page and ">Videos<" in page
    token = csrf(page)
    again = client.post(f"/gallery-sections/{section.id}/add", data={
        "csrf_token": token, "url": "https://example.org/x", "title": "Bad", "description": "kept"}).text
    assert 'value="https://example.org/x"' in again and ">kept</textarea>" in again  # what was typed comes back
    assert re.search(r'href="/video-gallery" class="current"', again)
