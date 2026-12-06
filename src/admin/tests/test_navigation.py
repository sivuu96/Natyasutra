"""Where you go after a click or a save (2026-12-07): the back link goes to the page you came
from (app/trail.py), "Save and go back" returns there, deleting returns to the list, and a
mistake on a new form keeps what was typed."""

import re

import pytest
from fastapi.testclient import TestClient

from app import artforms, mailer
from app.main import app
from app.models import Collection, DimCategory, ItemCategory, Membership
from tests.conftest import make_account, make_class, make_video


@pytest.fixture
def admin(db):
    return make_account(db, "anitha@invis.in", "admin")


@pytest.fixture
def client(db, refs, admin):
    client = TestClient(app)
    token = lambda path: re.search(r'name="csrf_token" value="([^"]+)"', client.get(path).text).group(1)  # noqa: E731
    client.post("/login", data={"email": "anitha@invis.in", "csrf_token": token("/login")})
    pin = [p for to, p in mailer._outbox if to == "anitha@invis.in"][-1]
    client.post("/login/code", data={"pin": pin, "csrf_token": token("/login/code")})
    return client


def open_from(client, path: str, came_from: str | None):
    return client.get(path, headers={"referer": f"http://testserver{came_from}"} if came_from else {})


def back_link(html: str) -> tuple[str, str]:
    href, label = re.search(r'<p><a href="([^"]+)">&larr; ([^<]+)</a></p>', html).groups()
    return href.replace("&amp;", "&"), label.strip()


def csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def dance_class(db, admin, refs, title="Kathak Beginners"):
    cls = make_class(db, admin, title)
    db.get(Collection, cls.id).area_id = refs["dance"]
    db.commit()
    return cls


def test_the_back_link_goes_where_you_came_from_and_keeps_the_search(db, refs, admin, client):
    cls = dance_class(db, admin, refs)
    assert back_link(open_from(client, f"/classes/{cls.id}", None).text) == ("/classes/section/dance", "Dance classes")
    open_from(client, "/latest", "/")
    assert back_link(open_from(client, f"/classes/{cls.id}", "/latest").text) == ("/latest", "Latest")
    # another tab of the same class still goes back to Latest
    assert back_link(open_from(client, f"/classes/{cls.id}?tab=videos", f"/classes/{cls.id}").text)[0] == "/latest"
    open_from(client, "/classes/section/dance?q=Kath", "/")
    href, label = back_link(open_from(client, f"/classes/{cls.id}", "/classes/section/dance?q=Kath").text)
    assert (href, label) == ("/classes/section/dance?q=Kath", "Dance classes (search: Kath)")


def test_a_video_opened_from_a_class_goes_back_to_the_class(db, refs, admin, client):
    cls = dance_class(db, admin, refs)
    video = make_video(db, "Lesson 1")
    db.add(Membership(collection_item_id=cls.id, item_id=video.id, display_order=1))
    db.commit()
    open_from(client, "/classes/section/dance", "/")
    open_from(client, f"/classes/{cls.id}?tab=videos", "/classes/section/dance")
    assert back_link(open_from(client, f"/media/{video.id}", f"/classes/{cls.id}?tab=videos").text) == (
        f"/classes/{cls.id}?tab=videos", "Kathak Beginners")
    # back on the class (after the browser's Back button, too), its way back is the list again
    assert back_link(open_from(client, f"/classes/{cls.id}?tab=videos", f"/media/{video.id}").text)[0] \
        == "/classes/section/dance"
    assert back_link(open_from(client, f"/classes/{cls.id}", "/classes/section/dance").text)[0] \
        == "/classes/section/dance"


def test_save_and_go_back_returns_to_the_page_you_came_from(db, refs, admin, client):
    cls = dance_class(db, admin, refs)
    open_from(client, "/latest", "/")
    page = open_from(client, f"/classes/{cls.id}", "/latest").text
    assert "Save and go back to Latest" in page
    form = {"csrf_token": csrf(page), "title": "Kathak Beginners", "area_id": str(refs["dance"]), "format": "class",
            "visibility": "public", "teacher_id": str(refs["guru"])}
    here = {"referer": f"http://testserver/classes/{cls.id}"}
    response = client.post(f"/classes/{cls.id}/details", data=form, headers=here, follow_redirects=False)
    assert response.headers["location"] == f"/classes/{cls.id}?tab=details"  # Save stays
    response = client.post(f"/classes/{cls.id}/details", data={**form, "then": "back"}, headers=here,
                           follow_redirects=False)
    assert response.headers["location"] == "/latest"
    response = client.post(f"/classes/{cls.id}/details", data={**form, "title": "", "then": "back"}, headers=here,
                           follow_redirects=False)
    assert response.headers["location"] == f"/classes/{cls.id}?tab=details"  # a mistake stays to be fixed


def test_deleting_a_class_returns_to_its_list(db, refs, admin, client):
    cls = dance_class(db, admin, refs)
    open_from(client, "/classes/section/dance?q=Kath", "/")
    page = open_from(client, f"/classes/{cls.id}", "/classes/section/dance?q=Kath").text
    response = client.post(f"/classes/{cls.id}/delete", data={"csrf_token": csrf(page)},
                           headers={"referer": f"http://testserver/classes/{cls.id}"}, follow_redirects=False)
    assert response.headers["location"] == "/classes/section/dance?q=Kath"
    other = make_class(db, admin, "Webinar One")
    db.get(Collection, other.id).format = "webinar"
    db.commit()
    response = client.post(f"/classes/{other.id}/delete", data={"csrf_token": csrf(page)}, follow_redirects=False)
    assert response.headers["location"] == "/workshops"  # opened from nowhere: its usual list


def test_a_mistake_on_a_new_form_keeps_what_was_typed(db, refs, admin, client):
    page = client.get("/classes/new?format=workshop").text
    response = client.post("/classes/new", data={"csrf_token": csrf(page), "title": "Summer Intensive",
                                                 "area_id": "", "format": "workshop"})
    assert response.status_code == 200 and "Please choose a section" in response.text
    assert 'value="Summer Intensive"' in response.text
    assert re.search(r'<option value="workshop"\s+selected>', response.text)
    response = client.post("/products/new", data={"csrf_token": csrf(page), "title": "Ghungroo", "sku": ""})
    assert 'value="Ghungroo"' in response.text


def test_add_a_class_from_an_art_form_starts_with_that_art_form(db, refs, admin, client):
    root = DimCategory(code="dance-dance", domain="dance", label="Dance")
    db.add(root)
    db.flush()
    db.get(DimCategory, refs["kathak"]).parent_id = root.id
    db.commit()
    html = client.get(f"/art-forms/{refs['kathak']}?tab=classes").text
    link = re.search(r'href="(/classes/new\?[^"]+)"', html).group(1).replace("&amp;", "&")
    page = client.get(link).text
    assert "Its art form will be <strong>Kathak</strong>" in page
    response = client.post("/classes/new", data={"csrf_token": csrf(page), "title": "Kathak Tatkar",
                                                 "area_id": str(refs["dance"]), "format": "class",
                                                 "category_id": str(refs["kathak"])}, follow_redirects=False)
    class_id = int(re.search(r"/classes/(\d+)", response.headers["location"]).group(1))
    assert db.query(ItemCategory).filter_by(item_id=class_id, category_id=refs["kathak"], is_primary=True).one()
    assert [i.id for i, _, _ in artforms.classes_of(db, refs["kathak"])] == [class_id]


def test_free_has_a_removed_list_and_playlists_can_be_removed_and_deleted(db, refs, admin, client):
    from app import items
    playlist = items.create_collection(db, admin, "video_playlist", "Adavus on YouTube", area_id=refs["dance"])
    assert "Adavus on YouTube" in client.get("/free?tab=dance").text
    open_from(client, "/free?tab=dance", "/")
    page = open_from(client, f"/playlists/{playlist.id}", "/free?tab=dance").text
    assert back_link(page) == ("/free?tab=dance", "Free dance") and "Delete this playlist" in page
    here = {"referer": f"http://testserver/playlists/{playlist.id}"}
    client.post(f"/playlists/{playlist.id}/remove", data={"csrf_token": csrf(page)}, headers=here)
    assert "Adavus on YouTube" not in client.get("/free?tab=dance").text
    removed = client.get("/free?tab=dance&status=archived").text
    assert "Adavus on YouTube" in removed and "Removed free dance video playlists" in removed
    response = client.post(f"/playlists/{playlist.id}/delete", data={"csrf_token": csrf(page)}, headers=here,
                           follow_redirects=False)
    assert response.headers["location"] == "/free?tab=dance"
    assert "has been deleted" in client.get("/free?tab=dance").text  # the message, shown once
    assert "Adavus on YouTube" not in client.get("/free?tab=dance&status=archived").text


def test_a_removed_free_album_is_under_free_removed_not_music(db, refs, admin, client):
    from app import items
    from app.models import Item, Price
    album = items.create_collection(db, admin, "album", "Free Ragas")
    db.add(Price(item_id=album.id, price_kind="fresh", access_model="free", is_active=True))
    db.get(Item, album.id).status = "archived"
    db.commit()
    assert "Free Ragas" in client.get("/free?tab=albums&status=archived").text
    assert "Free Ragas" not in client.get("/free?tab=albums").text
    assert "Free Ragas" not in client.get("/music?status=archived").text
