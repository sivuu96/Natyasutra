"""End-to-end checks through the pages: navigation, tabs, and who may do what."""

import re

import pytest
from fastapi.testclient import TestClient

from app import mailer
from app.main import app
from app.models import Collection, Item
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
    for tab, marker in [("details", "Save details"), ("videos", "Videos in this class"),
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
    response = client.post("/classes/new", data={"csrf_token": token, "title": "Odissi Basics"},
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
    response = client.post(f"/classes/{cls.id}/details", data={
        "csrf_token": token, "title": cls.title, "short_description": "", "description": "",
        "status": "published", "visibility": "public", "level_id": "", "category_id": "", "teacher_id": ""},
        follow_redirects=True)
    assert "go live yet" in response.text
    assert "a teacher" in response.text and "live video" in response.text and "price" in response.text
    db.expire_all()
    assert db.get(Item, cls.id).status == "draft"


def test_articles_list_and_form_render(db, refs):
    make_account(db, "anitha@invis.in", "admin")
    sign_in("anitha@invis.in")
    assert client.get("/articles").status_code == 200
    assert "Add an article" in client.get("/articles").text
    assert client.get("/articles/new").status_code == 200


def test_videos_tab_shows_order_preview_trailer_and_price(db, refs):
    from app import classes as svc
    admin = make_account(db, "anitha@invis.in", "admin")
    superadmin = make_account(db, "sudheesh@invis.in", "superadmin")
    cls = make_class(db, admin)
    first, second = make_video(db, "Lesson one"), make_video(db, "Lesson two")
    svc.add_video(db, cls, first.id, admin)
    svc.add_video(db, cls, second.id, admin)
    svc.toggle_preview(db, cls, first.id, admin)
    svc.set_trailer(db, cls, second.id, admin)
    svc.set_price(db, cls, superadmin, {"access": "subscription", "price": "500",
                                        "period_value": "1", "period_unit": "years"})
    sign_in("anitha@invis.in")
    page = client.get(f"/classes/{cls.id}?tab=videos").text
    assert "Lesson one" in page and "Lesson two" in page
    assert "Free preview: on" in page
    assert "Trailer" in page
    assert page.index("Lesson one") < page.index("Lesson two")
    pricing = client.get(f"/classes/{cls.id}?tab=pricing").text
    assert "₹500 for 1 year" in pricing


def test_a_class_can_be_removed_or_deleted_from_its_details_tab(db, refs):
    admin = make_account(db, "anitha@invis.in", "admin")
    keep = make_class(db, admin, "Guru's Kathak")
    gone = make_class(db, admin, "Made by mistake")
    sign_in("anitha@invis.in")
    details = client.get(f"/classes/{keep.id}").text
    assert "Remove from the site" in details and "Delete this class" in details
    assert r"confirm(&#34;Delete \&#34;Guru\u0027s Kathak\&#34;? It will" in details  # quotes can't break the script

    token = token_for(f"/classes/{keep.id}")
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
    assert client.get(f"/classes/{gone.id}").status_code == 404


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
