"""Signed preview links (app/preview_token.py): drafts on the real pages, for the team only."""

from __future__ import annotations

import time
from datetime import timedelta

import pytest

from app import models as m
from app import preview_token
from conftest import NOW, a_class, block, guru, mudras_from_seed
from site_api.config import get_settings

SECRET = "s" * 40


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    monkeypatch.setattr(get_settings(), "preview_secret", SECRET)


def token(**kw) -> str:
    return preview_token.make(SECRET, 7, **kw)


def get(client, path, tok=None, **params):
    if tok is not None:
        params["preview"] = tok
    return client.get("/api/compose", params={"path": path, **params})


def test_drafts_show_only_with_a_signed_link(client, db):
    a_class(db, "draft-class", status="draft")
    a_class(db, "in-review", status="review")
    hidden = guru(db, "Hidden Guru", live=False)
    for path in ("/classes/draft-class", "/classes/in-review", f"/gurus/{hidden.id}"):
        assert get(client, path).status_code == 404
        r = get(client, path, token())
        assert r.status_code == 200, path
        assert r.headers["cache-control"] == "private, no-store"
        assert r.headers["x-robots-tag"] == "noindex, nofollow"


def test_publish_dates_are_ignored_but_deleted_and_archived_content_stays_hidden(client, db):
    soon = a_class(db, "soon")
    soon.published_from = NOW + timedelta(days=3)
    old = a_class(db, "old", status="archived")
    gone = a_class(db, "gone", status="draft")
    gone.deleted_at = NOW
    for row in (soon, gone):
        db.merge(row)
    db.commit()
    assert get(client, "/classes/soon", token()).status_code == 200
    assert get(client, f"/classes/{old.slug}", token()).status_code == 404
    assert get(client, "/classes/gone", token()).status_code == 404


def test_a_switched_off_page_can_be_previewed(client, db):
    db.query(m.CmsPageTemplate).filter_by(code="about").update({"is_active": False})
    db.commit()
    assert get(client, "/about").status_code == 404
    assert get(client, "/about", token()).json()["page"]["template"] == "about"


def test_picked_drafts_and_unpublished_mudras_appear_in_a_preview(client, db):
    mudras_from_seed(db, publish=False)
    assert get(client, "/mudra/pataka").status_code == 404
    body = get(client, "/mudra/pataka", token()).json()
    assert body["page"]["template"] == "mudra"
    groups = block(get(client, "/mudras", token()).json(), "class_grid")["slots"]["items"]
    assert len(groups) == 2


def test_a_link_can_show_the_site_at_a_later_moment(client, db):
    db.query(m.CmsPlacement).filter_by(id=2).update({"starts_at": NOW + timedelta(days=10)})
    db.commit()
    slugs = lambda r: [b["block_slug"] for b in r.json()["blocks"]]  # noqa: E731
    assert "story" not in slugs(get(client, "/", token()))
    assert "story" in slugs(get(client, "/", token(at=NOW + timedelta(days=11))))


@pytest.mark.parametrize("bad", ["", "nonsense", "v1.e30.xyz",
                                 preview_token.make("o" * 40, 7),                       # another secret
                                 preview_token.make(SECRET, 7, now=time.time() - 3 * 3600)])   # expired
def test_a_bad_link_is_refused_and_shows_nothing(client, db, bad):
    a_class(db, "draft-class", status="draft")
    r = get(client, "/classes/draft-class", bad)
    assert r.status_code == 401 and r.headers["cache-control"] == "private, no-store"
    assert get(client, "/", bad).status_code == 401              # not even the public page: the link is wrong


def test_previews_are_off_without_the_secret(client, monkeypatch):
    tok = token()
    monkeypatch.setattr(get_settings(), "preview_secret", "")
    r = get(client, "/", tok)
    assert r.status_code == 401 and "not set up" in r.json()["detail"]


def test_the_website_can_check_a_link_first(client):
    r = client.get("/api/preview", params={"token": token(at=NOW)})
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["at"] == "2026-12-17T10:00"
    r = client.get("/api/preview", params={"token": "nonsense"})
    assert r.status_code == 401 and r.json()["detail"] == "This is not a preview link."


def test_a_preview_does_not_change_what_visitors_get(client, db):
    a_class(db, "draft-class", status="draft")
    assert get(client, "/classes/draft-class", token()).status_code == 200
    assert get(client, "/classes/draft-class").status_code == 404
    assert "/classes/draft-class" not in [p["path"] for p in client.get("/api/sitemap").json()["pages"]]
