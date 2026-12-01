import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import mailer
from app.main import app
from app.models import ContentChange, Item
from tests.conftest import make_account, make_item

client = None


@pytest.fixture(autouse=True)
def fresh_client():
    """A new client (and cookie jar) for every test, so one test's sign-in can't leak into another."""
    global client
    client = TestClient(app)
    yield


def csrf_from(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def sign_in(email: str) -> None:
    token = csrf_from(client.get("/login").text)
    client.post("/login", data={"email": email, "csrf_token": token})
    pin = [p for to, p in mailer._outbox if to == email][-1]
    token = csrf_from(client.get("/login/code").text)
    client.post("/login/code", data={"pin": pin, "csrf_token": token})


def test_editor_publishes_an_item_and_the_change_is_recorded(db):
    editor = make_account(db, "editor@example.org", "admin")
    item = make_item(db, "Beginners Lessons", status="draft")
    sign_in(editor.email)

    page = client.get(f"/content/{item.id}")
    assert page.status_code == 200 and "Is it live on the site?" in page.text
    token = csrf_from(page.text)
    response = client.post(f"/content/{item.id}", data={
        "csrf_token": token, "title": "Beginners Lessons", "short_description": "Start here.",
        "status": "published", "visibility": "public",
    }, follow_redirects=False)
    assert response.status_code == 303

    db.expire_all()
    assert db.get(Item, item.id).status == "published"
    change = db.execute(select(ContentChange).where(ContentChange.item_id == item.id)).scalar_one()
    assert change.action == "publish"
    assert change.changed_fields == {"fields": ["short_description", "status", "visibility"]}


def test_blank_title_is_refused_with_a_plain_message(db):
    editor = make_account(db, "editor@example.org", "admin")
    item = make_item(db)
    sign_in(editor.email)
    token = csrf_from(client.get(f"/content/{item.id}").text)
    client.post(f"/content/{item.id}", data={
        "csrf_token": token, "title": "   ", "short_description": "", "status": "draft",
        "visibility": "hidden"}, follow_redirects=False)
    page = client.get(f"/content/{item.id}")
    assert "Please give the item a title." in page.text
    db.expire_all()
    assert db.get(Item, item.id).title == "Beginners Lessons"


def test_only_superadmin_can_open_who_can_sign_in(db):
    make_account(db, "admin@example.org", "admin")
    sign_in("admin@example.org")
    assert client.get("/admins").status_code == 403


def test_superadmin_can_add_an_admin(db):
    make_account(db, "boss@example.org", "superadmin")
    sign_in("boss@example.org")
    token = csrf_from(client.get("/admins").text)
    response = client.post("/admins", data={"email": "new@example.org", "csrf_token": token},
                           follow_redirects=False)
    assert response.status_code == 303
    assert "new@example.org" in client.get("/admins").text
