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
PAGES = {"home": "/", "class": "/classes/adavus", "dance-classes": "/dance-classes"}


@pytest.mark.parametrize("name", PAGES)
def test_the_website_fixtures_are_what_the_api_sends(client, db, name):
    build(db)
    now = json.dumps(compose(client, PAGES[name]), indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    file = FIXTURES / f"{name}.json"
    if os.environ.get("SITE_API_WRITE_FIXTURES") == "1" or not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(now, encoding="utf-8")
    assert file.read_text(encoding="utf-8") == now, (
        f"the API's {PAGES[name]} changed: if meant, write the fixtures again "
        "(SITE_API_WRITE_FIXTURES=1 pytest tests/test_web_fixtures.py) and run the website's tests")
