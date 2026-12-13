"""End-to-end checks through the pages: navigation, tabs, and who may do what."""

import re

import pytest
from fastapi.testclient import TestClient

from app import mailer
from app.main import app
from app.models import Account, Collection, Item, Media
from tests.conftest import make_account, make_class, make_video


@pytest.fixture(autouse=True)
def fresh_client():
    global client
    client = TestClient(app)
    yield


def csrf_from(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def sign_in(email: str) -> None:
    client.post("/login", data={"email": email, "csrf_token": csrf_from(client.get("/login").text)})
    pin = [p for to, p in mailer._outbox if to == email][-1]
    client.post("/login/code", data={"pin": pin, "csrf_token": csrf_from(client.get("/login/code").text)})


def token_for(path: str) -> str:
    return csrf_from(client.get(path).text)


def test_content_redirects_to_classes(db):
    make_account(db, "anitha@invis.in", "admin")
    sign_in("anitha@invis.in")
    response = client.get("/content", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/classes"


def test_class_tabs_render_for_an_admin(db, refs):
    admin = make_account(db, "anitha@invis.in", "admin")
    cls = make_class(db, admin)
    make_video(db, "Lesson 1")
    sign_in("anitha@invis.in")
    for tab, marker in [("details", "Save details"), ("videos", "Lessons"),
                        ("pricing", "Only a superadmin can change prices"), ("history", "History")]:
        page = client.get(f"/classes/{cls.id}?tab={tab}")
        assert page.status_code == 200 and marker in page.text, tab
    assert "Before this class can go live" in client.get(f"/classes/{cls.id}").text


def test_admins_cannot_save_prices(db, refs):
    admin = make_account(db, "anitha@invis.in", "admin")
    cls = make_class(db, admin)
    sign_in("anitha@invis.in")
    token = token_for(f"/classes/{cls.id}?tab=pricing")
    response = client.post(f"/classes/{cls.id}/pricing", data={"csrf_token": token, "access": "pay_once",
                                                               "price": "1"}, follow_redirects=False)
    assert response.status_code == 403


def test_superadmin_can_save_a_price(db, refs):
    make_account(db, "sudheesh@invis.in", "superadmin")
    admin = make_account(db, "anitha@invis.in", "admin")
    cls = make_class(db, admin)
    sign_in("sudheesh@invis.in")
    token = token_for(f"/classes/{cls.id}?tab=pricing")
    response = client.post(f"/classes/{cls.id}/pricing", data={"csrf_token": token, "access": "pay_once",
                                                               "price": "1500"}, follow_redirects=False)
    assert response.status_code == 303
    assert "₹1,500, pay once" in client.get(f"/classes/{cls.id}?tab=pricing").text


def test_creating_a_class_from_the_page(db, refs):
    make_account(db, "anitha@invis.in", "admin")
    sign_in("anitha@invis.in")
    token = token_for("/classes/new")
    response = client.post("/classes/new", data={"csrf_token": token, "title": "Odissi Basics", "area_id": str(refs["dance"])},
                           follow_redirects=False)
    assert response.status_code == 303
    created = db.query(Item).filter_by(title="Odissi Basics").one()
    assert response.headers["location"].startswith(f"/classes/{created.id}")
    assert db.get(Collection, created.id).kind == "programme"


def test_blocked_publish_shows_the_missing_items(db, refs):
    admin = make_account(db, "anitha@invis.in", "admin")
    cls = make_class(db, admin)
    sign_in("anitha@invis.in")
    token = token_for(f"/classes/{cls.id}")
    response = client.post(f"/items/{cls.id}/publish", data={"csrf_token": token, "action": "now",
                                                             "back": f"/classes/{cls.id}"}, follow_redirects=True)
    assert "go live yet" in response.text
    assert "a teacher" in response.text and "live video" in response.text and "price" in response.text
    db.expire_all()
    assert db.get(Item, cls.id).status == "draft"


def test_articles_list_and_form_render(db, refs):
    make_account(db, "anitha@invis.in", "admin")
    sign_in("anitha@invis.in")
    assert client.get("/articles").status_code == 200  # goes to Latest updates
    assert "Add a latest update" in client.get("/articles").text
    assert client.get("/articles/updates/new").status_code == 200
    assert "Add a piece of media coverage" in client.get("/articles/media").text
    assert client.get("/articles/media/new").status_code == 200


def test_videos_tab_shows_order_lessons_trailers_and_price(db, refs):
    from app import classes as svc
    admin = make_account(db, "anitha@invis.in", "admin")
    superadmin = make_account(db, "sudheesh@invis.in", "superadmin")
    cls = make_class(db, admin)
    first, second = make_video(db, "Lesson one"), make_video(db, "Lesson two")
    svc.add_video(db, cls, first.id, admin)
    db.get(Media, second.id).source = "youtube"
    db.commit()
    svc.add_video(db, cls, second.id, admin)
    svc.set_price(db, cls, superadmin, {"access": "subscription", "price": "500",
                                        "period_value": "1", "period_unit": "years"})
    sign_in("anitha@invis.in")
    page = client.get(f"/classes/{cls.id}?tab=videos").text
    assert "Lesson one" in page and "Lesson two" in page
    assert "Vimeo · paid" in page and "YouTube · free" in page
    assert "Free preview" not in page
    # two lists: the Vimeo lesson under Lessons, the YouTube video under Trailers
    assert page.index('id="lessons"') < page.index("Lesson one") < page.index('id="trailers"') < page.index("Lesson two")
    pricing = client.get(f"/classes/{cls.id}?tab=pricing").text
    assert "₹500 for 1 year" in pricing


def test_a_class_can_be_removed_or_deleted_from_its_more_tab(db, refs):
    admin = make_account(db, "anitha@invis.in", "admin")
    keep = make_class(db, admin, "Guru's Kathak")
    gone = make_class(db, admin, "Made by mistake")
    sign_in("anitha@invis.in")
    assert "Delete this class" not in client.get(f"/classes/{keep.id}").text  # not on the first tab
    details = client.get(f"/classes/{keep.id}?tab=more").text
    assert "Remove from the site" in details and "Delete this class" in details
    assert r"confirm(&#34;Delete \&#34;Guru\u0027s Kathak\&#34;? It will" in details  # quotes can't break the script

    token = token_for(f"/classes/{keep.id}?tab=more")
    response = client.post(f"/classes/{keep.id}/remove", data={"csrf_token": token}, follow_redirects=True)
    assert "Removed from the site" in response.text
    listed = client.get("/classes").text
    assert "Guru&#39;s Kathak" not in listed and "Made by mistake" in listed
    assert "Guru&#39;s Kathak" in client.get("/classes?status=archived").text

    token = token_for(f"/classes/{gone.id}")
    response = client.post(f"/classes/{gone.id}/delete", data={"csrf_token": token}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/classes"
    assert "Made by mistake" in client.get("/classes").text  # the flash names it once
    assert "Made by mistake" not in client.get("/classes").text
    assert "Deleted on" in client.get(f"/classes/{gone.id}").text  # read-only, kept (review, 2026-12-13)


def test_search_finds_a_class_by_its_teacher_and_only_counts_videos(db, refs):
    from app.models import ItemContributor
    admin = make_account(db, "anitha@invis.in", "admin")
    cls = make_class(db, admin, "Mohiniyattam")
    db.add(ItemContributor(item_id=cls.id, contributor_id=refs["guru"], role_id=refs["primary"], display_order=0))
    db.commit()
    make_video(db, "Guru Test")
    make_video(db, "Cholkettu by Guru Test (trailer)")
    sign_in("anitha@invis.in")
    found = client.get("/search?q=guru test").text
    assert f'<a href="/classes/{cls.id}">Mohiniyattam</a>' in found
    assert "Cholkettu" not in found
    assert "in their title: 2." in found and 'href="/media?q=guru%20test"' in found


def _price_free(db, item):
    from app.models import Price
    db.add(Price(item_id=item.id, access_model="free", price_kind="fresh", price_inr=0, is_active=True))
    db.commit()


def test_sections_workshops_and_free_each_list_their_own(db, refs):
    from app.models import Collection, DimClassArea
    admin = make_account(db, "anitha@invis.in", "admin")
    dance = make_class(db, admin, "Kathak Basics")
    music = make_class(db, admin, "Carnatic Vocal")
    workshop = make_class(db, admin, "Navarasa Workshop")
    webinar = make_class(db, admin, "Dance As An Education")
    for item, area, fmt, mode in [(dance, "dance", "class", None), (music, "music", "class", None),
                                  (workshop, "dance", "workshop", "hybrid"), (webinar, "dance", "webinar", "online")]:
        c = db.get(Collection, item.id)
        c.area_id, c.format, c.delivery_mode = refs[area], fmt, mode
    db.commit()
    _price_free(db, music)
    sign_in("anitha@invis.in")

    nav = client.get("/").text
    assert 'href="/classes/section/dance"' in nav and 'href="/classes/section/music"' in nav
    assert 'href="/workshops"' in nav and 'href="/free/albums"' in nav and ">Music<" in nav
    assert 'href="/latest"' not in nav  # Latest is a tick box on each class now, not a page

    dance_page = client.get("/classes/section/dance").text
    assert "Kathak Basics" in dance_page and "Carnatic Vocal" not in dance_page and "Navarasa" not in dance_page
    music_page = client.get("/classes/section/music").text
    assert "Carnatic Vocal" not in music_page  # free: listed under Free
    paid = make_class(db, admin, "Hindustani Vocal")
    db.get(Collection, paid.id).area_id = refs["music"]
    db.commit()
    music_page = client.get("/classes/section/music").text
    assert "Hindustani Vocal" in music_page and ">Published<" in music_page

    workshops = client.get("/workshops").text
    assert "Navarasa Workshop" in workshops and "Dance As An Education" in workshops and "Kathak Basics" not in workshops
    hybrid = client.get("/workshops?mode=hybrid").text
    assert "Navarasa Workshop" in hybrid and "Dance As An Education" not in hybrid
    assert "Navarasa" not in client.get("/workshops?type=webinar").text

    free = client.get("/free/music").text
    assert "Carnatic Vocal" in free and "Free music albums" not in free
    assert "Free music albums" in client.get("/free/albums").text
    assert "Carnatic Vocal" not in client.get("/free/dance").text

    assert client.get(f"/classes/{workshop.id}").text.count('class="current" aria-current="page">Workshops<') == 1
    assert client.get("/classes/section/yoga").status_code == 404

    db.add(DimClassArea(code="yoga", label="Yoga classes", short_label="Yoga", category_domain="yoga",
                        category_label="Yoga style", sort_order=4))
    db.commit()
    home = client.get("/").text  # a new section needs no code
    assert 'href="/classes/section/yoga"' in home and ">Yoga classes</summary>" in home  # its own group
    assert client.get("/classes/section/yoga").status_code == 200


def test_details_save_the_section_type_and_how_people_attend(db, refs):
    from app.models import Collection, DimCategory
    admin = make_account(db, "anitha@invis.in", "admin")
    cls = make_class(db, admin, "Ghazal Workshop")
    vocal = DimCategory(code="music-vocal", domain="music", label="Vocal")
    db.add(vocal)
    db.commit()
    sign_in("anitha@invis.in")
    form = {"title": cls.title, "short_description": "", "description": "", "status": "draft",
            "visibility": "public", "level_id": "", "teacher_id": "", "area_id": str(refs["music"]),
            "format": "workshop", "delivery_mode": "in_person", "venue": "Kochi"}
    client.post(f"/classes/{cls.id}/details", data={**form, "csrf_token": token_for(f"/classes/{cls.id}")})
    # the art form is on the Categories tab, and must be one of the section's
    wrong = client.post(f"/classes/{cls.id}/categories", data={"category_id": str(refs["kathak"]), "level_id": "",
                        "csrf_token": token_for(f"/classes/{cls.id}?tab=categories")}, follow_redirects=True)
    assert "Please choose a music style from Music classes" in wrong.text
    client.post(f"/classes/{cls.id}/categories", data={"category_id": str(vocal.id), "level_id": str(refs["level"]),
                "csrf_token": token_for(f"/classes/{cls.id}?tab=categories")})
    db.expire_all()
    c = db.get(Collection, cls.id)
    assert (c.area_id, c.format, c.delivery_mode, c.venue) == (refs["music"], "workshop", "in_person", "Kochi")
    assert c.level_id == refs["level"]
    from app import classes as svc
    assert svc._primary_category(db, cls.id).id == vocal.id
    # saving Details again keeps the categories it no longer shows
    client.post(f"/classes/{cls.id}/details", data={**form, "csrf_token": token_for(f"/classes/{cls.id}")})
    db.expire_all()
    assert db.get(Collection, cls.id).level_id == refs["level"] and svc._primary_category(db, cls.id).id == vocal.id
    assert "Ghazal Workshop" in client.get("/workshops?section=music&mode=in_person").text


def test_a_new_class_needs_a_section(db, refs):
    make_account(db, "anitha@invis.in", "admin")
    sign_in("anitha@invis.in")
    response = client.post("/classes/new", data={"csrf_token": token_for("/classes/new"), "title": "No home"},
                           follow_redirects=True)
    assert "Please choose a section" in response.text
    assert db.query(Item).filter_by(title="No home").count() == 0


def test_class_lists_count_all_and_removed(db, refs):
    from app.models import Collection
    admin = make_account(db, "anitha@invis.in", "admin")
    for title, status in [("One", "draft"), ("Two", "published"), ("Gone", "archived")]:
        item = make_class(db, admin, title)
        item.status = status
        db.get(Collection, item.id).area_id = refs["dance"]
    db.commit()
    sign_in("anitha@invis.in")
    page = client.get("/classes/section/dance").text
    assert 'All <span class="count count-plain">2</span>' in page
    assert 'Removed <span class="count count-plain">1</span>' in page


def test_workshops_have_no_ready_column_or_need_attention(db, refs):
    from app.models import Collection
    admin = make_account(db, "anitha@invis.in", "admin")
    item = make_class(db, admin, "Navarasa Workshop")
    c = db.get(Collection, item.id)
    c.area_id, c.format = refs["dance"], "workshop"
    db.commit()
    sign_in("anitha@invis.in")
    page = client.get("/workshops").text
    assert "Navarasa Workshop" in page
    assert "Ready?" not in page and "Need attention" not in page and "Missing:" not in page
    assert "Navarasa Workshop" in client.get("/workshops?attention=1").text  # an old link still lists everything
    assert "Need attention" in client.get("/classes/section/dance").text


def test_the_all_count_follows_the_filters(db, refs):
    from app.models import Collection
    admin = make_account(db, "anitha@invis.in", "admin")
    for title, status in [("One", "draft"), ("Two", "published"), ("Three", "published"), ("Gone", "archived")]:
        item = make_class(db, admin, title)
        item.status = status
        db.get(Collection, item.id).area_id = refs["dance"]
    db.commit()
    sign_in("anitha@invis.in")
    assert 'All <span class="count count-plain">3</span>' in client.get("/classes/section/dance").text
    live = client.get("/classes/section/dance?status=published").text
    assert 'All <span class="count count-plain">2</span>' in live
    assert 'Removed <span class="count count-plain">1</span>' in live
    assert 'All <span class="count count-plain">1</span>' in client.get("/classes/section/dance?q=Thr").text


def test_a_section_switched_off_leaves_the_sidebar_but_its_classes_keep_it(db, refs):
    from app.models import Collection, DimClassArea
    admin = make_account(db, "anitha@invis.in", "admin")
    cls = make_class(db, admin, "Melam")
    db.get(Collection, cls.id).area_id = refs["music"]
    db.get(DimClassArea, refs["music"]).is_active = False
    db.commit()
    sign_in("anitha@invis.in")
    home = client.get("/").text
    assert "/classes/section/music" not in home and "/classes/section/dance" in home
    free = client.get("/free").text
    assert "/free/music" not in free and "/free/albums" in free
    details = client.get(f"/classes/{cls.id}").text
    assert "Music classes (not shown in the sidebar)" in details
    client.post(f"/classes/{cls.id}/details", data={
        "csrf_token": token_for(f"/classes/{cls.id}"), "title": "Melam", "short_description": "",
        "description": "", "status": "draft", "visibility": "public", "level_id": "", "teacher_id": "",
        "category_id": "", "area_id": str(refs["music"]), "format": "class", "delivery_mode": "", "venue": ""})
    db.expire_all()
    assert db.get(Collection, cls.id).area_id == refs["music"]


def test_saving_never_publishes_and_the_publish_card_does(db, refs):
    from app import classes as svc
    admin = make_account(db, "anitha@invis.in", "admin")
    make_account(db, "sudheesh@invis.in", "superadmin")
    cls = make_class(db, admin)
    video = make_video(db, "Lesson 1")
    svc.add_video(db, cls, video.id, admin)
    svc.set_price(db, cls, admin, {"access": "pay_once", "price": "900"})
    sign_in("sudheesh@invis.in")
    token = token_for(f"/classes/{cls.id}")
    client.post(f"/classes/{cls.id}/details", data={
        "csrf_token": token, "title": cls.title, "short_description": "", "description": "", "status": "published",
        "visibility": "public", "level_id": "", "category_id": "", "teacher_id": str(refs["guru"])})
    db.expire_all()
    assert db.get(Item, cls.id).status == "draft"
    page_html = client.get(f"/classes/{cls.id}").text
    assert "On the site" in page_html and "Saving never publishes" in page_html
    from app import latest
    from app.models import Collection
    db.get(Collection, cls.id).area_id = refs["dance"]  # only dance classes can be in Latest
    db.commit()
    latest.set_shown(db, db.get(Account, db.get(Item, cls.id).created_by), db.get(Item, cls.id), True)
    response = client.post(f"/items/{cls.id}/publish", data={"csrf_token": token, "action": "now",
                                                             "back": f"/classes/{cls.id}"}, follow_redirects=True)
    assert "Published" in response.text and "top of Latest" in response.text
    db.expire_all()
    assert db.get(Item, cls.id).status == "published" and db.get(Item, cls.id).published_from is not None
    from app.models import Latest
    assert db.get(Latest, cls.id) is not None  # ticked: a first publish puts it at the top of Latest
