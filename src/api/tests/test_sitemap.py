"""GET /api/sitemap lists every page that composes, and nothing that would be "not found"."""

import json
from pathlib import Path

import jsonschema
from conftest import a_class, category, compose, guru, mudras_from_seed

from app import models as m

SCHEMA = json.loads((Path(__file__).parent.parent / "contract" / "sitemap.schema.json").read_text(encoding="utf-8"))


def _paths(client):
    r = client.get("/api/sitemap")
    assert r.status_code == 200
    assert r.headers["cache-control"].startswith("public")
    body = r.json()
    assert not list(jsonschema.Draft202012Validator(SCHEMA).iter_errors(body))
    return {p["path"]: p for p in body["pages"]}


def test_lists_fixed_pages_and_live_content_only(client, db):
    form = category(db, "bharatanatyam", "Bharatanatyam")
    leela = guru(db, "Leela Samson", form)
    hidden = guru(db, "Not Yet", form, live=False)
    a_class(db, "adavus", form=form, teacher=leela)
    a_class(db, "draft-class", form=form, status="draft")
    mudras_from_seed(db)

    pages = _paths(client)
    assert {"/", "/dance-classes", "/gurus", "/mudras", "/about", "/contact"} <= set(pages)
    assert "/search" not in pages                                   # results pages are not indexed
    assert pages["/classes/adavus"]["subject"] == "class"
    assert pages["/classes/adavus"]["updated_on"]
    assert f"/gurus/{leela.id}-leela-samson" in pages
    assert pages["/art-forms/bharatanatyam"]["subject"] == "dance_form"
    assert "/mudra/pataka" in pages and "/mudras/asamyuta-hasta" in pages
    assert "/classes/draft-class" not in pages
    assert not any(p.startswith(f"/gurus/{hidden.id}-") for p in pages)
    assert pages["/"]["subject"] is None
    assert len(pages) == len(set(pages))


def test_every_listed_page_composes_at_its_own_address(client, db):
    form = category(db, "kathak", "Kathak")
    a_class(db, "tatkar", form=form, teacher=guru(db, "Pandit Birju", form))
    mudras_from_seed(db)
    for path in _paths(client):
        page = compose(client, path)["page"]
        assert page["canonical_path"] == path, path


def test_a_switched_off_route_is_left_out(client, db):
    a_class(db, "adavus")
    db.query(m.CmsPageTemplate).filter_by(subject="class").update({"is_active": False})
    db.commit()
    assert not any(p.startswith("/classes/") for p in _paths(client))
