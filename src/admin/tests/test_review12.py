"""The eighth review (2026-12-10): quotes from an art form's artists, live classes only on art forms and
programmes, deleting an artist, deleting a video, track or photo, and the art form texts tidied."""

from pathlib import Path

import pytest

from app import artforms, items, people
from app.content import ValidationError
from app.models import (
    ArtFormQuote, Contributor, ContributorArea, ContributorLink, DimCategory, DimRole, Item, ItemContributor, Membership,
)
from tests.conftest import make_class, make_video
from tests.test_review3 import admin, client, csrf  # noqa: F401 (admin and client are fixtures)

DDL = Path(__file__).resolve().parents[2] / "db" / "ddl"


def _kathak(db, refs) -> DimCategory:
    kathak = db.get(DimCategory, refs["kathak"])
    root = DimCategory(code="dance-dance", domain="dance", label="Dance")
    db.add(root)
    db.flush()
    kathak.parent_id = root.id
    db.commit()
    return kathak


def _artist(db, refs, name, category_id) -> Contributor:
    person = Contributor(contributor_type="guru", display_name=name, status="active")
    db.add(person)
    db.flush()
    db.add(ContributorArea(contributor_id=person.id, area_id=refs["dance"], main_category_id=category_id))
    db.commit()
    return person


# ---------- 2. quotes from the art form's artists ----------

def test_each_artist_of_an_art_form_can_have_a_quote_and_picture_in_order(db, refs, admin, client):
    kathak = _kathak(db, refs)
    pali, rani = _artist(db, refs, "Pali Chandra", kathak.id), _artist(db, refs, "Rani Karna", kathak.id)
    other = _artist(db, refs, "Someone Else", None)
    page = client.get(f"/art-forms/{kathak.id}?tab=gurus").text
    assert "Their quotes on the page" in page and f'id="quote-{pali.id}"' in page and "Someone Else" not in page

    client.post(f"/art-forms/{kathak.id}/quotes/{pali.id}", data={
        "csrf_token": csrf(page), "quote": "  Kathak is   a prayer in motion. ", "picture": "https://img.example/p.jpg",
        "display_order": "2"})
    client.post(f"/art-forms/{kathak.id}/quotes/{rani.id}", data={
        "csrf_token": csrf(page), "quote": "Every step tells a story.", "picture": "", "display_order": "1"})
    db.expire_all()
    shown = artforms.shown_quotes(db, kathak.id)
    assert [(q.quote_text, p.display_name) for q, p in shown] == [
        ("Every step tells a story.", "Rani Karna"), ("Kathak is a prayer in motion.", "Pali Chandra")]
    assert shown[1][0].picture_key == "https://img.example/p.jpg" and shown[0][0].picture_key is None

    assert artforms.save_quote(db, admin, kathak, rani.id, {"quote": "Every step tells a story.",
                                                            "display_order": "1"}) is False  # unchanged
    with pytest.raises(ValidationError, match="main art form is Kathak"):
        artforms.save_quote(db, admin, kathak, other.id, {"quote": "Hello"})
    with pytest.raises(ValidationError, match="whole number"):
        artforms.save_quote(db, admin, kathak, rani.id, {"quote": "x", "display_order": "first"})
    with pytest.raises(ValidationError, match="must be a link"):
        artforms.save_quote(db, admin, kathak, rani.id, {"quote": "x", "picture": "photo.jpg"})

    assert artforms.save_quote(db, admin, kathak, rani.id, {"quote": "", "display_order": "1"}) is True
    assert db.get(ArtFormQuote, (kathak.id, rani.id)) is None  # cleared: taken off

    db.get(ContributorArea, (pali.id, refs["dance"])).main_category_id = None
    db.commit()
    assert artforms.shown_quotes(db, kathak.id) == []  # no longer of this art form: not shown, still kept
    assert db.get(ArtFormQuote, (kathak.id, pali.id)) is not None


# ---------- 5 and 6. live only ----------

def test_art_forms_and_programmes_list_and_count_live_classes_only(db, refs, admin, client):
    kathak = _kathak(db, refs)
    from app.models import Collection, ItemCategory
    live, draft = make_class(db, admin, "Kathak Live"), make_class(db, admin, "Kathak Draft")
    for cls in (live, draft):
        db.add(ItemCategory(item_id=cls.id, category_id=kathak.id, is_primary=True))
        db.get(Collection, cls.id).level_id = refs["level"]
    live.status = "published"
    db.commit()
    assert [i.title for i, _, _ in artforms.classes_of(db, kathak.id)] == ["Kathak Live"]
    assert [i.title for i, _, _ in artforms.classes_in(db, refs["level"])] == ["Kathak Live"]
    assert next(r for r in artforms.art_forms(db) if r.category.id == kathak.id).live_classes == 1
    tab = client.get(f"/art-forms/{kathak.id}?tab=classes").text
    assert "Kathak Live" in tab and "Kathak Draft" not in tab and 'name="status"' not in tab
    assert "Kathak Draft" not in client.get(f"/programmes/{refs['level']}").text
    for path in ("/art-forms", "/programmes"):
        listing = client.get(path).text
        assert "Live classes" in listing and "Classes (live)" not in listing


# ---------- 4. deleting an artist ----------

def test_an_artist_with_nothing_in_the_accounts_can_be_deleted(db, refs, admin, client):
    kathak = _kathak(db, refs)
    person = _artist(db, refs, "Old Duplicate", kathak.id)
    cls = make_class(db, admin)
    role = DimRole(code="teacher", label="Teacher")
    db.add(role)
    db.flush()
    db.add(ItemContributor(item_id=cls.id, contributor_id=person.id, role_id=role.id, display_order=0))
    db.add(ArtFormQuote(category_id=kathak.id, contributor_id=person.id, quote_text="Hi", display_order=0))
    db.commit()
    page = client.get(f"/people/{person.id}").text
    assert "Delete this artist" in page
    client.post(f"/people/{person.id}/delete", data={"csrf_token": csrf(page)})
    db.expire_all()
    assert db.get(Contributor, person.id).deleted_at is not None
    assert db.query(ItemContributor).filter_by(contributor_id=person.id).count() == 0
    assert db.get(ArtFormQuote, (kathak.id, person.id)) is None
    assert client.get(f"/people/{person.id}").status_code == 404
    assert "Old Duplicate" not in client.get("/people").text
    assert all(g.id != person.id for g, _ in artforms.gurus_of(db, kathak.id))


def test_an_artist_the_accounts_need_cannot_be_deleted(db, refs, admin, client):
    person = db.get(Contributor, refs["guru"])
    db.add(ContributorLink(account_id=admin.id, contributor_id=person.id))
    db.commit()
    assert people.delete_blockers(db, person) == ["1 sign-in"]
    page = client.get(f"/people/{person.id}").text
    assert "can't be deleted" in page and "Delete this artist" not in page
    with pytest.raises(ValidationError, match="1 sign-in"):
        people.delete_contributor(db, admin, person)
    assert db.get(Contributor, person.id).deleted_at is None


# ---------- 4. deleting a video, track or photo ----------

def test_a_video_can_be_deleted_once_nothing_uses_it(db, refs, admin, client):
    cls = make_class(db, admin)
    video = make_video(db, "Old upload")
    db.add(Membership(collection_item_id=cls.id, item_id=video.id, display_order=1))
    db.commit()
    page = client.get(f"/media/{video.id}").text
    assert "taken out of everything listed above" in page and "Delete this video" not in page
    with pytest.raises(ValidationError, match="used in Kathak Beginners"):
        items.delete_media(db, db.get(Item, video.id), admin)

    db.query(Membership).filter_by(item_id=video.id).delete()
    db.commit()
    page = client.get(f"/media/{video.id}").text
    assert "Delete this video" in page
    response = client.post(f"/media/{video.id}/delete", data={"csrf_token": csrf(page)}, follow_redirects=False)
    assert response.headers["location"] == "/media"
    db.expire_all()
    assert db.get(Item, video.id).deleted_at is not None
    assert client.get(f"/media/{video.id}").status_code == 404


# ---------- 3. the art form texts ----------

def test_the_art_form_tidy_file_cuts_the_old_boxes_and_makes_bold_titles_headings():
    sql = (DDL / "041_drop_art_form_leftovers.sql").read_text(encoding="utf-8")
    for box in ("Banner text", "Mudra", "Quote"):
        assert f"LOCATE('<h2>{box}</h2>', s.html_text)" in sql
    assert "'</p><h2>$1</h2><p>'" in sql  # a bold title on its own line becomes a heading
    assert sql.count("c.kind = 'category'") == 4  # art form pages only
    assert "DELETE s FROM cnt_content_section" in sql
