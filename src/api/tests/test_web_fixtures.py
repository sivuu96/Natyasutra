"""The website's test fixtures (src/web/tests/fixtures) are real responses of this API, for the demo site in
demo_site.py. They are committed. When the composer's output changes on purpose, this test fails until they are
written again with

    SITE_API_WRITE_FIXTURES=1 pytest tests/test_web_fixtures.py

and the website's tests then run against what the API really sends."""

import json
import os
from pathlib import Path

import pytest
from conftest import compose
from demo_site import build

FIXTURES = Path(__file__).resolve().parents[2] / "web" / "tests" / "fixtures"
PAGES = {
    # fixed pages
    "home": "/", "dance-classes": "/dance-classes", "beyond-dance": "/beyond-dance", "workshops": "/workshops",
    "free": "/free", "music": "/music", "gurus": "/gurus", "shop": "/shop", "latest": "/latest",
    "photo-gallery": "/photo-gallery", "video-gallery": "/video-gallery", "search": "/search?q=adavu",
    "mudras": "/mudras", "about": "/about", "contact": "/contact",
    # subject pages
    "class": "/classes/adavus", "guru": "/gurus/1-leela-samson", "dance-form": "/art-forms/bharatanatyam",
    "video": "/videos/alarippu", "playlist": "/free/first-steps", "album": "/music/rhythms-of-the-temple",
    "collection": "/collections/complete-margam", "gallery": "/galleries/december-festival",
    "article": "/latest/why-adavus-matter", "product": "/shop/practice-ghungroo", "page": "/pages/our-story",
    "mudra": "/mudra/pataka", "mudra-group": "/mudras/asamyuta-hasta",
}


@pytest.mark.parametrize("name", PAGES)
def test_the_website_fixtures_are_what_the_api_sends(client, db, name):
    build(db)
    path, _, query = PAGES[name].partition("?")
    params = dict(p.split("=", 1) for p in query.split("&")) if query else {}
    now = json.dumps(compose(client, path, **params), indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    file = FIXTURES / f"{name}.json"
    if os.environ.get("SITE_API_WRITE_FIXTURES") == "1" or not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(now, encoding="utf-8")
    assert file.read_text(encoding="utf-8") == now, (
        f"the API's {PAGES[name]} changed: if meant, write the fixtures again "
        "(SITE_API_WRITE_FIXTURES=1 pytest tests/test_web_fixtures.py) and run the website's tests")


def test_the_website_sitemap_fixture_is_what_the_api_sends(client, db):
    """tests/sitemap.json (beside the page fixtures, not among them): GET /api/sitemap for the demo site. It lists
    every demo page above except search results."""
    build(db)
    body = client.get("/api/sitemap").json()
    listed = {p["path"] for p in body["pages"]}
    assert {path for path in PAGES.values() if "?" not in path} <= listed
    assert not any(p.startswith("/search") for p in listed)
    now = json.dumps(body, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    file = FIXTURES.parent / "sitemap.json"
    if os.environ.get("SITE_API_WRITE_FIXTURES") == "1" or not file.exists():
        file.write_text(now, encoding="utf-8")
    assert file.read_text(encoding="utf-8") == now, (
        "the API's sitemap changed: if meant, write it again "
        "(SITE_API_WRITE_FIXTURES=1 pytest tests/test_web_fixtures.py) and run the website's tests")
