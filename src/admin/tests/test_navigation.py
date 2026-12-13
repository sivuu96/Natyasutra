"""Where you go after a click or a save (2026-12-07): the back link goes to the page you came
from (app/trail.py), "Save and go back" returns there, deleting returns to the list, and a
mistake on a new form keeps what was typed."""

import re
import time

import pytest
from fastapi.testclient import TestClient

from app import artforms, mailer
from app.main import app
from app.models import Collection, DimCategory, Item, ItemCategory, Membership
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
    open_from(client, "/art-forms", "/")
    assert back_link(open_from(client, f"/classes/{cls.id}", "/art-forms").text) == ("/art-forms", "Art forms")
    # another tab of the same class still goes back to Art forms
    assert back_link(open_from(client, f"/classes/{cls.id}?tab=videos", f"/classes/{cls.id}").text)[0] == "/art-forms"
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
    open_from(client, "/art-forms", "/")
    page = open_from(client, f"/classes/{cls.id}", "/art-forms").text
    assert "Save and go back to Art forms" in page
    form = {"csrf_token": csrf(page), "title": "Kathak Beginners", "area_id": str(refs["dance"]), "format": "class",
            "visibility": "public", "teacher_id": str(refs["guru"])}
    here = {"referer": f"http://testserver/classes/{cls.id}"}
    response = client.post(f"/classes/{cls.id}/details", data=form, headers=here, follow_redirects=False)
    assert response.headers["location"] == f"/classes/{cls.id}?tab=details"  # Save stays
    response = client.post(f"/classes/{cls.id}/details", data={**form, "then": "back"}, headers=here,
                           follow_redirects=False)
    assert response.headers["location"] == "/art-forms"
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
    assert artforms.classes_of(db, refs["kathak"]) == []  # a new class is not live yet
    db.get(Item, class_id).status = "published"
    db.commit()
    assert [i.id for i, _, _ in artforms.classes_of(db, refs["kathak"])] == [class_id]


def test_free_has_a_removed_list_and_playlists_can_be_removed_and_deleted(db, refs, admin, client):
    from app import items
    playlist = items.create_collection(db, admin, "video_playlist", "Adavus on YouTube", area_id=refs["dance"])
    assert "Adavus on YouTube" in client.get("/free/dance").text
    open_from(client, "/free/dance", "/")
    page = open_from(client, f"/playlists/{playlist.id}", "/free/dance").text
    assert back_link(page) == ("/free/dance", "Free dance videos") and "Delete this playlist" not in page
    page = open_from(client, f"/playlists/{playlist.id}?tab=more", "/free/dance").text
    assert "Delete this playlist" in page  # out of the way, under More
    here = {"referer": f"http://testserver/playlists/{playlist.id}"}
    client.post(f"/playlists/{playlist.id}/remove", data={"csrf_token": csrf(page)}, headers=here)
    assert "Adavus on YouTube" not in client.get("/free/dance").text
    removed = client.get("/free/dance?status=archived").text
    assert "Adavus on YouTube" in removed and "Removed free dance videos" in removed
    response = client.post(f"/playlists/{playlist.id}/delete", data={"csrf_token": csrf(page)}, headers=here,
                           follow_redirects=False)
    assert response.headers["location"] == "/free/dance"
    assert "has been deleted" in client.get("/free/dance").text  # the message, shown once
    assert "Adavus on YouTube" not in client.get("/free/dance?status=archived").text


def test_a_removed_free_album_is_under_free_removed_not_music(db, refs, admin, client):
    from app import items
    from app.models import Item, Price
    album = items.create_collection(db, admin, "album", "Free Ragas")
    db.add(Price(item_id=album.id, price_kind="fresh", access_model="free", is_active=True))
    db.get(Item, album.id).status = "archived"
    db.commit()
    assert "Free Ragas" in client.get("/free/albums?status=archived").text
    assert "Free Ragas" not in client.get("/free/albums").text
    assert "Free Ragas" not in client.get("/music?status=archived").text


def test_confirm_its_you_is_never_a_way_back(db, refs, client, monkeypatch):
    """Admins and policies > an admin > a change asks 'Confirm it's you' > after confirming, the admin's
    page goes back to Admins and policies, not to the confirm page (which led back to the admin: a loop)."""
    boss = make_account(db, "boss@invis.in", "superadmin")
    other = make_account(db, "sudheesh@invis.in", "superadmin")
    signed_in = TestClient(app)
    token = lambda path: csrf(signed_in.get(path).text)  # noqa: E731
    signed_in.post("/login", data={"email": "boss@invis.in", "csrf_token": token("/login")})
    pin = [p for to, p in mailer._outbox if to == "boss@invis.in"][-1]
    signed_in.post("/login/code", data={"pin": pin, "csrf_token": token("/login/code")})
    open_from(signed_in, "/admins", "/")
    page = open_from(signed_in, f"/admins/{other.id}", "/admins").text
    here = f"/admins/{other.id}"
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 11 * 60)  # the sign-in confirmation has run out
    response = signed_in.post(f"{here}/superadmin", data={"csrf_token": csrf(page)},
                              headers={"referer": f"http://testserver{here}"}, follow_redirects=False)
    confirm = response.headers["location"]
    assert confirm.startswith("/confirm?next=")
    page = open_from(signed_in, confirm, here).text
    signed_in.post("/confirm/send", data={"csrf_token": csrf(page), "next": here},
                   headers={"referer": f"http://testserver{confirm}"})
    page = open_from(signed_in, confirm, confirm).text
    pin = [p for to, p in mailer._outbox if to == "boss@invis.in"][-1]
    response = signed_in.post("/confirm", data={"csrf_token": csrf(page), "pin": pin, "next": here},
                              headers={"referer": f"http://testserver{confirm}"}, follow_redirects=False)
    assert response.headers["location"] == here
    assert back_link(open_from(signed_in, here, confirm).text) == ("/admins", "Admins and policies")
    # the browser's Back button to the confirm page, once confirmed, goes on to the page it was for
    response = open_from(signed_in, confirm, here)
    assert response.url.path == here and back_link(response.text)[0] == "/admins"
    assert boss.id


def test_going_back_from_confirm_without_confirming_is_not_a_loop(db, refs, client, monkeypatch):
    """The case reported: a change asks 'Confirm it's you', and you go back without confirming."""
    other = make_account(db, "sudheesh@invis.in", "superadmin")
    me = make_account(db, "boss@invis.in", "superadmin")
    signed_in = TestClient(app)
    token = lambda path: csrf(signed_in.get(path).text)  # noqa: E731
    signed_in.post("/login", data={"email": me.email, "csrf_token": token("/login")})
    pin = [p for to, p in mailer._outbox if to == me.email][-1]
    signed_in.post("/login/code", data={"pin": pin, "csrf_token": token("/login/code")})
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 11 * 60)
    open_from(signed_in, "/admins", "/")
    here = f"/admins/{other.id}"
    page = open_from(signed_in, here, "/admins").text
    confirm = signed_in.post(f"{here}/superadmin", data={"csrf_token": csrf(page)},
                             headers={"referer": f"http://testserver{here}"}, follow_redirects=False).headers["location"]
    page = open_from(signed_in, confirm, here).text
    assert 'href="/admins/' in page  # its own "Go back" link
    for came_from in (confirm, "/admins"):  # its "Go back" link, or the browser's Back button
        assert back_link(open_from(signed_in, here, came_from).text) == ("/admins", "Admins and policies")
    page = open_from(signed_in, confirm, here).text  # asked again, and back again: still no loop
    assert back_link(open_from(signed_in, here, confirm).text)[0] == "/admins"


def test_a_page_the_app_sends_you_to_is_dropped_from_a_trail_kept_before(db):
    from types import SimpleNamespace

    from app import trail
    old = SimpleNamespace(session={trail.SESSION_KEY: [["/admins", "Admins and policies"],
                                                       ["/confirm?next=%2Fadmins%2F3", "Confirm it's you"],
                                                       ["/admins/3", "sudheesh"]]})
    assert [u for u, _ in trail._stored(old)] == ["/admins", "/admins/3"]


def test_a_form_shown_again_with_a_mistake_keeps_its_back_link(db, refs, admin, client):
    open_from(client, "/classes/section/dance", "/")
    page = open_from(client, "/classes/new?area=dance", "/classes/section/dance").text
    assert back_link(page)[0] == "/classes/section/dance"
    response = client.post("/classes/new", data={"csrf_token": csrf(page), "title": "", "area_id": str(refs["dance"]),
                                                 "format": "class"},
                           headers={"referer": "http://testserver/classes/new?area=dance"})
    assert response.status_code == 200 and back_link(response.text)[0] == "/classes/section/dance"


def test_no_back_link_ever_leads_into_a_loop(db, refs, admin, client, monkeypatch):
    """A long walk, with clicks forward, back links, the browser's Back button and a confirm page:
    at every page, following the back links never comes round to the page again."""
    cls = dance_class(db, admin, refs)
    video = make_video(db, "Lesson 1")
    db.add(Membership(collection_item_id=cls.id, item_id=video.id, display_order=1))
    db.commit()
    c, v = f"/classes/{cls.id}", f"/media/{video.id}"
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 11 * 60)  # so the confirm page asks
    walk = [("/art-forms", "/"), (c, "/art-forms"), (f"{c}?tab=videos", c), (v, f"{c}?tab=videos"),
            ("/confirm?next=" + v, v), (v, "/confirm?next=" + v), (f"{c}?tab=videos", v), (v, c),
            ("/classes/section/dance", "/"), (c, "/classes/section/dance"), ("/art-forms", c), (c, "/art-forms"),
            ("/confirm?next=" + c, c), (c, "/art-forms"), (v, c)]
    for n in range(len(walk)):
        for path, came_from in walk[:n + 1]:  # walk to step n, then click back links until there are none
            response = open_from(client, path, came_from)
        if response.url.path.startswith("/confirm"):
            continue
        url, html, seen = str(response.url).replace("http://testserver", ""), response.text, []
        while "&larr;" in html and len(seen) < 8:
            seen.append(url.split("?")[0])
            href = back_link(html)[0]
            assert not href.startswith("/confirm"), (walk[n], href)
            html, url = open_from(client, href, url).text, href
        seen.append(url.split("?")[0])
        assert len(seen) == len(set(seen)), (walk[n], seen)  # no page came round again


def test_an_add_form_is_used_up_once_something_is_added(db, refs, admin, client):
    """Dance classes > Add a class > added: the new class goes back to Dance classes (not to an empty Add
    form), and so do "Save and go back" and deleting it."""
    open_from(client, "/classes/section/dance", "/")
    form_url = "/classes/new?area=dance"
    page = open_from(client, form_url, "/classes/section/dance").text
    data = {"csrf_token": csrf(page), "title": "Odissi Basics", "area_id": str(refs["dance"]), "format": "class"}
    client.post("/classes/new", data={**data, "title": ""}, headers={"referer": f"http://testserver{form_url}"})
    response = client.post("/classes/new", data=data, headers={"referer": f"http://testserver{form_url}"},
                           follow_redirects=False)
    new = response.headers["location"]
    page = open_from(client, new, form_url).text
    assert back_link(page) == ("/classes/section/dance", "Dance classes")
    class_id = re.search(r"/classes/(\d+)", new).group(1)
    here = {"referer": f"http://testserver{new}"}
    form = {"csrf_token": csrf(page), "title": "Odissi Basics", "area_id": str(refs["dance"]), "format": "class",
            "visibility": "public", "then": "back"}
    response = client.post(f"/classes/{class_id}/details", data=form, headers=here, follow_redirects=False)
    assert response.headers["location"] == "/classes/section/dance"
    response = client.post(f"/classes/{class_id}/delete", data={"csrf_token": csrf(page)}, headers=here,
                           follow_redirects=False)
    assert response.headers["location"] == "/classes/section/dance"


def test_deleted_items_are_not_links_and_an_error_page_goes_back(db, refs, admin, client):
    from app import items
    from app.models import Item, ItemMedia
    cls = dance_class(db, admin, refs, "Old Class")
    video = make_video(db, "Intro")
    db.add(ItemMedia(item_id=cls.id, media_id=video.id, role="hero"))
    db.commit()
    open_from(client, f"/classes/{cls.id}", None)
    items.delete_item(db, db.get(Item, cls.id), admin)
    for path in ("/", "/activity?view=content"):
        html = client.get(path).text
        assert "Old Class <span class=\"muted\">(deleted)</span>" in html and f'/classes/{cls.id}"' not in html
        assert f'/items/{cls.id}"' not in html
    assert items.used_in(db, video.id)["as_image"] == []
    open_from(client, "/art-forms", "/")
    # an address with no class is the error page; a deleted class opens read-only (review, 2026-12-13)
    response = open_from(client, "/classes/999999", "/art-forms")  # an old bookmark or link
    assert response.status_code == 404 and 'href="/art-forms">&larr; Back to Art forms' in response.text
    assert "Deleted on" in client.get(f"/classes/{cls.id}").text
