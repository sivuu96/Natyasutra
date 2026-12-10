"""Art forms and programmes (2026-12-07): one place for each, a new one from the class form, and
hidden ones kept on the classes that have them."""

import re

import pytest
from fastapi.testclient import TestClient

from app import artforms, items
from app import classes as svc
from app.content import ValidationError
from app.main import app
from app.models import Collection, DimCategory, DimLevel, Item, ItemCategory
from tests.conftest import make_account, make_class


@pytest.fixture
def admin(db):
    return make_account(db, "anitha@invis.in", "admin")


@pytest.fixture
def dance(db, refs):
    """The 'Dance' heading with Kathak inside it, as on the real data."""
    root = DimCategory(code="dance-dance", domain="dance", label="Dance")
    db.add(root)
    db.flush()
    kathak = db.get(DimCategory, refs["kathak"])
    kathak.parent_id = root.id
    db.commit()
    return root


def sign_in(client, email: str) -> None:
    from app import mailer
    client.post("/login", data={"email": email, "csrf_token": csrf(client, "/login")})
    pin = [p for to, p in mailer._outbox if to == email][-1]
    client.post("/login/code", data={"pin": pin, "csrf_token": csrf(client, "/login/code")})


def csrf(client, path: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', client.get(path).text).group(1)


def test_a_new_art_form_gets_its_page_and_can_be_chosen_at_once(db, refs, dance, admin):
    form = artforms.create_art_form(db, admin, "Manipuri")
    assert form.parent_id == dance.id and form.domain == "dance" and form.is_active
    page = artforms.page_of(db, form.id)
    assert page is not None and page.title == "Manipuri" and page.status == "draft"
    assert items.item_url(db, page) == f"/art-forms/{form.id}"
    choices = {c.label for area, cats in svc.class_categories(db) if area.code == "dance" for c in cats}
    assert "Manipuri" in choices and "Dance" not in choices  # the heading is not an art form
    with pytest.raises(ValidationError, match="already an art form"):
        artforms.create_art_form(db, admin, "manipuri")


def test_saving_an_art_form_renames_its_page_and_hiding_keeps_it_on_its_classes(db, refs, dance, admin):
    form = artforms.create_art_form(db, admin, "Manipuri")
    cls = make_class(db, admin)
    cls.status = "published"  # the art form lists only live classes
    db.add(ItemCategory(item_id=cls.id, category_id=form.id, is_primary=True))
    db.commit()
    artforms.save_art_form(db, admin, form, {"label": "Manipuri dance", "slug": "Manipuri Dance!",
                                             "short_description": "From Manipur", "description": "Para one.",
                                             "sort_order": "3", "is_active": ""})
    page = artforms.page_of(db, form.id)
    assert (page.title, page.slug, page.short_description) == ("Manipuri dance", "manipuri-dance", "From Manipur")
    assert items.description_text(db, page.id) == "<p>Para one.</p>"
    assert not form.is_active and form.sort_order == 3
    assert all(c.id != form.id for _, cats in svc.class_categories(db) for c in cats)
    assert [i.id for i, _, _ in artforms.classes_of(db, form.id)] == [cls.id]  # the class keeps it
    assert [r.category.id for r in artforms.art_forms(db, hidden=True)] == [form.id]


def test_art_form_pages_leave_collections_and_open_on_the_art_form(db, refs, dance, admin):
    form = artforms.create_art_form(db, admin, "Manipuri")
    page = artforms.page_of(db, form.id)
    topic = items.create_collection(db, admin, "collection", "Gita Govindam")
    client = TestClient(app)
    sign_in(client, "anitha@invis.in")
    listing = client.get("/collections").text
    assert "Gita Govindam" in listing and "Manipuri" not in listing
    response = client.get(f"/collections/{page.id}", follow_redirects=False)
    assert response.headers["location"] == f"/art-forms/{form.id}?tab=details"
    for tab in ("details", "images", "classes", "gurus", "history"):
        assert client.get(f"/art-forms/{form.id}?tab={tab}").status_code == 200
    assert "Manipuri" in client.get("/art-forms").text
    assert topic.id


def test_a_new_art_form_or_programme_from_the_class_form_comes_back_to_the_class(db, refs, dance, admin):
    cls = make_class(db, admin)
    client = TestClient(app)
    sign_in(client, "anitha@invis.in")
    page = client.get(f"/classes/{cls.id}?tab=categories").text
    assert "New art form" in page and ">Programme<" in page
    assert "New art form" not in client.get(f"/classes/{cls.id}?tab=details").text  # categories have their own tab
    token = csrf(client, f"/classes/{cls.id}?tab=categories")
    back = f"/classes/{cls.id}?tab=categories"
    response = client.post("/art-forms/new", data={"csrf_token": token, "name": "Sattriya", "back": back},
                           follow_redirects=False)
    assert response.headers["location"] == back
    response = client.post("/programmes/new", data={"csrf_token": token, "name": "Advanced", "back": back},
                           follow_redirects=False)
    assert response.headers["location"] == back
    page = client.get(back).text
    assert "Sattriya" in page and "Advanced" in page
    response = client.post("/art-forms/new", data={"csrf_token": token, "name": "x", "back": "//evil.example"},
                           follow_redirects=False)
    assert response.headers["location"].startswith("/art-forms")


def test_programmes_are_ordered_have_unique_addresses_and_list_their_classes(db, refs, admin):
    advanced = artforms.create_programme(db, admin, "Advanced Course")
    assert advanced.slug == "advanced-course" and advanced.sort_order > db.get(DimLevel, refs["level"]).sort_order
    with pytest.raises(ValidationError, match="already a programme"):
        artforms.create_programme(db, admin, "advanced course")
    db.rollback()
    beginner = db.get(DimLevel, refs["level"])
    with pytest.raises(ValidationError, match="web address"):
        artforms.save_programme(db, admin, beginner, {"label": "Beginner", "slug": "advanced-course",
                                                      "sort_order": "0", "is_active": "1"})
    db.rollback()
    artforms.save_programme(db, admin, advanced, {"label": "Advanced Course", "slug": "advanced",
                                                  "description": "For dancers with five years", "sort_order": "0",
                                                  "is_active": "1"})
    assert [l.label for l in svc.class_options(db)["levels"]][0] == "Advanced Course"
    cls = make_class(db, admin)
    db.get(Collection, cls.id).level_id = advanced.id
    db.commit()
    assert artforms.classes_in(db, advanced.id) == []  # not live: not listed or counted
    assert next(r for r in artforms.programmes(db) if r.level.id == advanced.id).live_classes == 0
    cls.status = "published"
    db.commit()
    assert [i.id for i, _, _ in artforms.classes_in(db, advanced.id)] == [cls.id]
    assert next(r for r in artforms.programmes(db) if r.level.id == advanced.id).live_classes == 1


def test_a_hidden_programme_stays_on_its_class_and_is_shown_as_hidden(db, refs, admin):
    cls = make_class(db, admin)
    level = db.get(DimLevel, refs["level"])
    db.get(Collection, cls.id).level_id = level.id
    level.is_active = False
    db.commit()
    assert all(l.id != level.id for l in svc.class_options(db)["levels"])
    client = TestClient(app)
    sign_in(client, "anitha@invis.in")
    assert "Beginner (hidden)" in client.get(f"/classes/{cls.id}?tab=categories").text
    assert "Beginner" in client.get("/programmes?hidden=1").text
    assert db.get(Item, cls.id) is not None
