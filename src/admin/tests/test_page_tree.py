"""Pages: the site's own long reading in a tree, apart from articles (decided 2026-12-10)."""

import re

import pytest
from fastapi.testclient import TestClient

from app import mailer
from app import pages as svc
from app.content import ValidationError
from app.main import app
from app.models import ContentChange, Item, Page
from tests.conftest import make_account, make_collection


@pytest.fixture
def editor(db, refs):
    return make_account(db, "anitha@invis.in", "admin")


def new(db, editor, title, parent=None, collection=None, text=""):
    return svc.create_page(db, editor, {"title": title, "short_description": "", "description": text,
                                        "visibility": "public", "parent_id": str(parent.id) if parent else "",
                                        "collection_id": str(collection.id) if collection else ""})


def titles(rows):
    return [("  " * r.depth) + r.item.title for r in rows]


def test_pages_form_a_tree_in_order_and_start_not_live(db, editor):
    project = make_collection(db, editor, "project", "Gita Govinda")
    epic = new(db, editor, "Epic", collection=project, text="The epic.")
    intro = new(db, editor, "Introduction", parent=epic)
    structure = new(db, editor, "The Content Structure", parent=epic)
    new(db, editor, "Characters", parent=structure)
    assert epic.kind == "page" and epic.status == "draft" and epic.slug == "epic"
    assert titles(svc.tree(db)) == ["Epic", "  Introduction", "  The Content Structure", "    Characters"]
    assert db.get(Page, epic.id).collection_item_id == project.id
    assert db.get(Page, intro.id).collection_item_id is None  # it follows its top page
    assert svc.top_collection(db, db.get(Page, intro.id)).id == project.id
    assert [i.title for i in svc.ancestors(db, db.get(Page, structure.id))] == ["Epic"]
    assert [i.title for i, _ in svc.pages_of_collection(db, project.id)] == ["Epic"]


def test_pages_are_put_in_order_among_their_neighbours(db, editor):
    top = new(db, editor, "Top")
    a, b, c = (new(db, editor, t, parent=top) for t in ("A", "B", "C"))
    svc.move_page(db, c, db.get(Page, c.id), editor, "up")
    assert [i.title for i, _ in svc.children(db, top.id)] == ["A", "C", "B"]
    svc.move_page(db, a, db.get(Page, a.id), editor, "3")  # dragged to the last place
    assert [i.title for i, _ in svc.children(db, top.id)] == ["C", "B", "A"]


def test_a_page_cannot_go_under_itself_or_a_page_below_it(db, editor):
    top = new(db, editor, "Top")
    child = new(db, editor, "Child", parent=top)
    form = {"title": "Top", "visibility": "public", "parent_id": str(child.id), "collection_id": ""}
    with pytest.raises(ValidationError, match="under itself"):
        svc.update_page(db, top, db.get(Page, top.id), editor, form)
    assert top.id not in {r.item.id for r in svc.parent_choices(db, top)}
    assert child.id not in {r.item.id for r in svc.parent_choices(db, top)}


def test_moving_a_page_keeps_both_lists_in_order_and_is_logged(db, editor):
    one, two = new(db, editor, "One"), new(db, editor, "Two")
    a, b = new(db, editor, "A", parent=one), new(db, editor, "B", parent=one)
    svc.update_page(db, a, db.get(Page, a.id), editor,
                    {"title": "A", "visibility": "public", "parent_id": str(two.id), "collection_id": ""})
    assert [i.title for i, _ in svc.children(db, two.id)] == ["A"]
    assert db.get(Page, b.id).display_order == 1
    change = db.query(ContentChange).filter_by(item_id=a.id).order_by(ContentChange.id.desc()).first()
    assert change.after_json["under"] == "Two" and change.before_json["under"] == "One"


def test_a_page_under_another_belongs_to_no_collection_of_its_own(db, editor):
    project = make_collection(db, editor, "project", "Gita Govinda")
    top = new(db, editor, "Top", collection=project)
    child = new(db, editor, "Child", parent=top, collection=project)  # the choice is ignored under a parent
    assert db.get(Page, child.id).collection_item_id is None


def test_a_page_with_pages_under_it_cannot_be_deleted(db, editor):
    top = new(db, editor, "Top")
    child = new(db, editor, "Child", parent=top)
    with pytest.raises(ValidationError, match="pages under this one"):
        svc.delete_page(db, top, db.get(Page, top.id), editor)
    svc.delete_page(db, child, db.get(Page, child.id), editor)
    assert db.get(Item, child.id).deleted_at is not None
    svc.delete_page(db, top, db.get(Page, top.id), editor)
    assert svc.tree(db) == []


def test_search_shows_a_match_with_the_pages_above_it(db, editor):
    top = new(db, editor, "Epic")
    mid = new(db, editor, "Characters", parent=top)
    new(db, editor, "Krishna", parent=mid)
    new(db, editor, "Theme", parent=top)
    assert titles(svc.tree(db, q="krish")) == ["Epic", "  Characters", "    Krishna"]


def _csrf(text):
    return re.search(r'name="csrf_token" value="([^"]+)"', text).group(1)


def test_the_pages_screens_work_and_articles_are_separate(db, editor):
    project = make_collection(db, editor, "project", "Gita Govinda")
    epic = new(db, editor, "Epic", collection=project)
    theme = new(db, editor, "The Theme", parent=epic)
    client = TestClient(app)
    client.post("/login", data={"email": editor.email, "csrf_token": _csrf(client.get("/login").text)})
    pin = [p for to, p in mailer._outbox if to == editor.email][-1]
    client.post("/login/code", data={"pin": pin, "csrf_token": _csrf(client.get("/login/code").text)})
    home = client.get("/").text
    assert ">Articles<" in home and ">Pages<" in home and "Articles and pages" not in home
    listing = client.get("/pages").text
    assert "Epic" in listing and "The Theme" in listing and "Gita Govinda" in listing
    assert "Epic" not in client.get("/articles").text
    for tab in ("details", "images", "people", "categories", "more", "history"):
        assert client.get(f"/pages/{theme.id}?tab={tab}").status_code == 200
    detail = client.get(f"/pages/{epic.id}").text
    assert "The Theme" in detail and "Add a page under this one" in detail
    assert "Epic" in client.get(f"/collections/{project.id}").text
    page = client.get("/pages/new?parent=" + str(epic.id)).text
    response = client.post("/pages/new", data={"csrf_token": _csrf(page), "title": "Nature", "short_description": "",
                                               "description": "<p>Trees.</p>", "visibility": "public",
                                               "parent_id": str(epic.id), "collection_id": ""})
    assert response.status_code == 200
    assert [i.title for i, _ in svc.children(db, epic.id)] == ["The Theme", "Nature"]
    assert client.get(f"/items/{theme.id}", follow_redirects=False).headers["location"].startswith(f"/pages/{theme.id}")
