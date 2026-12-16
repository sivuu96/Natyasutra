"""The third review (2026-12-07): the published date in the class lists, "Show in Latest" as a tick box
on each class, workshop and album, SEO for every page of the site, and rich-text descriptions."""

import re
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import latest, mailer, publishing, richtext
from app.content import ValidationError
from app.main import app
from app.models import (Collection, ContentChange, ContributorProfile, DimLevel, Item, Latest, SitePage)
from tests.conftest import make_account, make_class, make_video

NOW = datetime(2026, 12, 7, 10, 0)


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


def dance_class(db, admin, refs, title="Kathak Basics"):
    cls = make_class(db, admin, title)
    db.get(Collection, cls.id).area_id = refs["dance"]
    db.commit()
    return cls


# ---------- 1. the class lists show when a class went live, not its price ----------

def test_a_class_section_lists_the_published_date_instead_of_the_price(db, refs, admin, client):
    live, draft = dance_class(db, admin, refs, "Live One"), dance_class(db, admin, refs, "Draft One")
    item = db.get(Item, live.id)
    item.status, item.published_from = "published", datetime(2025, 3, 14, 9, 0)
    db.commit()
    page = client.get("/classes/section/dance").text
    assert "<th>Published</th>" in page and "<th>Price</th>" not in page
    assert "14 Mar 2025" in page and "Not live" in page
    db.get(Collection, draft.id).format = "workshop"
    db.commit()
    workshops = client.get("/workshops").text  # sixth review: workshop, dates, teacher, status only
    assert re.findall(r"<th>([^<]*)</th>", workshops) == ["Workshop", "Dates", "Teacher", "Status"]


# ---------- 3. Latest is a tick box ----------

def test_a_new_class_starts_ticked_for_latest_and_can_be_unticked(db, refs, admin, client):
    form = client.get("/classes/new?area=dance").text
    assert re.search(r'name="show_in_latest" value="1"\s+checked', form)
    data = {"csrf_token": csrf(form), "title": "Odissi Basics", "area_id": str(refs["dance"]), "format": "class",
            "latest_box": "1", "show_in_latest": "1"}
    ticked = client.post("/classes/new", data=data, follow_redirects=False).headers["location"]
    unticked = client.post("/classes/new", data={**data, "title": "Odissi Two", "show_in_latest": ""},
                           follow_redirects=False).headers["location"]
    ticked_id, unticked_id = (int(re.search(r"/classes/(\d+)", u).group(1)) for u in (ticked, unticked))
    assert db.get(Latest, ticked_id) is not None and db.get(Latest, unticked_id) is None
    # a mistake keeps the box as it was
    again = client.post("/classes/new", data={**data, "title": "", "show_in_latest": ""}).text
    assert re.search(r'name="show_in_latest" value="1"\s+>', again)


def test_latest_lists_newest_first_and_a_first_publish_moves_to_the_top(db, refs, admin):
    older, newer = dance_class(db, admin, refs, "Older"), dance_class(db, admin, refs, "Newer")
    latest.set_shown(db, admin, db.get(Item, older.id), True)
    latest.set_shown(db, admin, db.get(Item, newer.id), True)
    db.get(Latest, older.id).added_at = datetime(2026, 1, 1)
    db.commit()
    assert [e.item.id for e in latest.entries(db, NOW)] == [newer.id, older.id]
    assert latest.never_published(db, db.get(Item, older.id))
    publishing.publish_item(db, db.get(Item, older.id), admin, {"action": "now"}, now=NOW)
    assert latest.to_top(db, db.get(Item, older.id))
    assert [e.item.id for e in latest.entries(db, NOW)] == [older.id, newer.id]
    assert not latest.never_published(db, db.get(Item, older.id))


def test_show_in_latest_ends_with_the_class_and_only_for_dance_classes(db, refs, admin):
    from app import items
    cls = dance_class(db, admin, refs)
    item = db.get(Item, cls.id)
    item.status, item.published_from = "published", datetime(2026, 1, 1)
    item.published_to = datetime(2026, 12, 10, 18, 0)  # the class's own take-off date
    db.commit()
    assert latest.set_shown(db, admin, item, True)
    assert not latest.set_shown(db, admin, item, True)  # unchanged
    # review, 2026-12-16: Latest has no date of its own; it ends when the class comes off the site
    assert latest.entries(db, NOW)[0].on_site
    after = latest.entries(db, datetime(2026, 12, 11))[0]
    assert not after.on_site and after.why_not == "Finished showing"
    assert latest.set_shown(db, admin, item, False)
    assert db.get(Latest, cls.id) is None
    # ninth review: dance classes only; not albums, workshops or other sections' classes
    album = items.create_collection(db, admin, "album", "Ragas")
    workshop = dance_class(db, admin, refs, "Kathak Workshop")
    db.get(Collection, workshop.id).format = "workshop"
    music = make_class(db, admin, "Carnatic Basics")
    db.commit()
    for other in (db.get(Item, album.id), db.get(Item, workshop.id), db.get(Item, music.id),
                  make_video(db, "Not a class")):
        with pytest.raises(ValidationError, match="Only dance classes"):
            latest.set_shown(db, admin, other, True)
    history = [c.changed_fields for c in db.query(ContentChange).filter_by(item_id=cls.id)]
    assert any("Latest" in (h or {}).get("fields", []) for h in history)


def test_latest_is_on_each_page_and_a_list_filter_not_a_page(db, refs, admin, client):
    cls = dance_class(db, admin, refs)
    assert client.get("/latest").status_code == 404 and 'href="/latest"' not in client.get("/").text
    page = client.get(f"/classes/{cls.id}").text
    assert "Show in Latest" in page and "Not in Latest." in page
    client.post(f"/items/{cls.id}/latest", data={"csrf_token": csrf(page), "show": "1", "until": "",
                                                 "back": f"/classes/{cls.id}"})
    page = client.get(f"/classes/{cls.id}").text
    assert "Not on the site yet: it is not live" in page
    # ninth review: the "In Latest" filter lists what Latest shows on the site now: ticked and live
    assert "Kathak Basics" not in client.get("/classes/section/dance?latest=1").text
    db.get(Item, cls.id).status = "published"
    db.commit()
    listed = client.get("/classes/section/dance?latest=1").text
    assert "Kathak Basics" in listed and 'title="Ticked: Show in Latest"' not in listed
    other = dance_class(db, admin, refs, "Bharatanatyam Basics")
    assert "Bharatanatyam Basics" not in client.get("/classes/section/dance?latest=1").text
    assert other.id
    assert 'name="latest"' not in client.get("/workshops").text  # only Dance classes has the filter


# ---------- 4. SEO for every page ----------

def test_gurus_programmes_and_art_forms_have_seo(db, refs, admin, client):
    from app.models import DimCategory
    guru = refs["guru"]
    page = client.get(f"/people/{guru}").text
    assert "Search engines and sharing" in page
    client.post(f"/people/{guru}/profile", data={
        "csrf_token": csrf(page), "display_name": "Guru Test", "contributor_type": "guru", "status": "active",
        "meta_title": "Guru Test, Kathak teacher", "meta_description": "Learn Kathak online with Guru Test.",
        "share_image_key": "https://img.example/guru.jpg"})
    profile = db.get(ContributorProfile, guru)
    db.refresh(profile)
    assert (profile.meta_title, profile.share_image_key) == ("Guru Test, Kathak teacher", "https://img.example/guru.jpg")

    level = refs["level"]
    page = client.get(f"/programmes/{level}").text
    data = {"csrf_token": csrf(page), "label": "Beginner", "slug": "beginners-course", "sort_order": "1",
            "is_active": "1", "description": "<p>For <strong>new</strong> dancers</p><script>x()</script>",
            "meta_title": "Beginner dance courses", "meta_description": "Start here.", "share_image_key": "picture.jpg"}
    assert "must be a link" in client.post(f"/programmes/{level}", data=data).text
    client.post(f"/programmes/{level}", data={**data, "share_image_key": "https://img.example/b.jpg"})
    programme = db.get(DimLevel, level)
    db.refresh(programme)
    assert programme.description == "<p>For <strong>new</strong> dancers</p>" and programme.meta_title == "Beginner dance courses"

    root = DimCategory(code="dance-dance", domain="dance", label="Dance")
    db.add(root)
    db.flush()
    db.get(DimCategory, refs["kathak"]).parent_id = root.id
    db.commit()
    from app import artforms
    artforms.make_page(db, admin, db.get(DimCategory, refs["kathak"]))
    page = client.get(f"/art-forms/{refs['kathak']}").text
    assert "Search engines and sharing" in page and 'name="share_image_key"' in page
    client.post(f"/art-forms/{refs['kathak']}", data={
        "csrf_token": csrf(page), "label": "Kathak", "slug": "kathak", "short_description": "", "description": "",
        "meta_title": "Learn Kathak online", "meta_description": "Kathak classes", "sort_order": "0", "is_active": "1"})
    art_page = artforms.page_of(db, refs["kathak"])
    db.refresh(art_page)
    assert art_page.meta_title == "Learn Kathak online"


def test_site_pages_have_seo_and_can_be_added_changed_and_taken_off(db, refs, admin, client):
    assert ">Site SEO<" in client.get("/").text
    page = client.get("/site/pages").text
    token = csrf(page)
    added = client.post("/site/pages/new", data={"csrf_token": token, "name": "Gurus", "path": "Gurus/"},
                        follow_redirects=False).headers["location"]
    found = db.query(SitePage).one()
    assert found.path == "/gurus" and added == f"/site/pages/{found.id}"
    assert "already has that address" in client.post("/site/pages/new", data={
        "csrf_token": token, "name": "Teachers", "path": "/gurus"}).text
    assert "small letters" in client.post(f"/site/pages/{found.id}", data={
        "csrf_token": token, "name": "Gurus", "path": "/our gurus!"}).text
    client.post(f"/site/pages/{found.id}", data={
        "csrf_token": token, "name": "Gurus", "path": "/gurus", "meta_title": "Our gurus",
        "meta_description": "Masters of Indian classical dance.", "share_image_key": "https://img.example/g.jpg"})
    db.refresh(found)
    assert (found.meta_title, found.share_image_key) == ("Our gurus", "https://img.example/g.jpg")
    assert "Our gurus" in client.get("/site/pages").text
    client.post(f"/site/pages/{found.id}/delete", data={"csrf_token": token})
    assert db.query(SitePage).count() == 0


# ---------- 5. rich text ----------

@pytest.mark.parametrize("raw, clean", [
    ("<p>Learn <b>Kathak</b> <i>now</i></p>", "<p>Learn <strong>Kathak</strong> <em>now</em></p>"),
    ('<p><a href="https://x.org/a?b=1&amp;c=2">site</a> <a href="javascript:alert(1)">bad</a></p>',
     '<p><a href="https://x.org/a?b=1&amp;c=2">site</a> bad</p>'),
    ('<p onclick="x()" style="color:red">Hi <span>there</span></p><script>alert(1)</script><img src=x onerror=y>',
     "<p>Hi there</p>"),
    ("<ul><li>One</li><li><p>Two</p></li></ul>", "<ul><li>One</li><li>Two</li></ul>"),
    ("<h2>Heading</h2>loose <strong>words</strong>", "<h2>Heading</h2><p>loose <strong>words</strong></p>"),
    ("Line one\nline two\n\n- a\n- b", "<p>Line one<br>line two</p><ul><li>a</li><li>b</li></ul>"),
    ('<p class="MsoNormal"><o:p></o:p>Word &amp; paste&nbsp;</p><p>&nbsp;</p>', "<p>Word &amp; paste</p>"),
    ('<a href="mailto:hi@natyasutra.in">mail</a> <a href="/gurus">gurus</a> <a href="//evil.example">x</a>',
     '<p><a href="mailto:hi@natyasutra.in">mail</a> <a href="/gurus">gurus</a> x</p>'),
    ("<iframe src=x>inside</iframe><style>p{}</style>after", "<p>after</p>"),
    ("   ", ""),
])
def test_rich_text_keeps_only_the_allowed_formatting(raw, clean):
    assert richtext.clean(raw) == clean
    assert richtext.clean(clean) == clean  # cleaning twice changes nothing


def test_a_class_description_keeps_its_links_and_bold_when_saved(db, refs, admin, client):
    """Before rich text, saving a class turned its description into plain text, losing the old site's links."""
    from app.models import ContentSection, DimSectionType
    cls = dance_class(db, admin, refs)
    section_type = db.query(DimSectionType).filter_by(code="description").one()
    db.add(ContentSection(item_id=cls.id, section_type_id=section_type.id, display_order=0,
                          html_text='<p>By <a href="https://pali.example">Guru Pali</a>, <b>live</b>.</p>'))
    db.commit()
    page = client.get(f"/classes/{cls.id}").text
    assert 'data-rich>&lt;p&gt;By &lt;a href=&#34;https://pali.example&#34;&gt;Guru Pali&lt;/a&gt;' in page
    form = {"csrf_token": csrf(page), "title": "Kathak Basics", "area_id": str(refs["dance"]), "format": "class",
            "visibility": "public", "short_description": "",
            "description": '<p>By <a href="https://pali.example">Guru Pali</a>, <strong>live</strong> and <em>new</em>.'
                           '</p><script>steal()</script>'}
    client.post(f"/classes/{cls.id}/details", data=form)
    saved = db.query(ContentSection).filter_by(item_id=cls.id, section_type_id=section_type.id).one()
    db.refresh(saved)
    assert saved.html_text == ('<p>By <a href="https://pali.example">Guru Pali</a>, <strong>live</strong> and '
                               '<em>new</em>.</p>')
    change = db.query(ContentChange).filter_by(item_id=cls.id).order_by(ContentChange.id.desc()).first()
    assert "<" not in str(change.after_json["description"])  # the history shows words, not tags


def test_biographies_are_rich_text(db, refs, admin, client):
    from app.models import ContributorProfile
    guru = refs["guru"]
    page = client.get(f"/people/{guru}?tab=biography").text
    assert 'data-rich' in page
    client.post(f"/people/{guru}/biography", data={"csrf_token": csrf(page),
                                                   "biography": "<h2>Awards</h2><ul><li><b>Padma Shri</b></li></ul>"})
    db.expire_all()
    assert db.get(ContributorProfile, guru).biography == "<h2>Awards</h2><ul><li><strong>Padma Shri</strong></li></ul>"


def test_the_sidebar_lights_up_only_the_closest_link(db, refs, admin, client):
    def current(path):
        return re.findall(r'<a href="([^"]+)" class="current"', client.get(path).text)
    assert current("/site/pages") == ["/site/pages"]  # not also Page blocks (/site)
    assert current("/site") == ["/site"]
    assert current("/revenue/rules") == ["/revenue/rules"]  # not also Revenue
    assert current("/revenue") == ["/revenue"]
