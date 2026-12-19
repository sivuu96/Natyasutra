"""The response's shape is the contract with the website (studio/docs/page-composer.md).

contract/compose.schema.json and contract/sitemap.schema.json are the JSON Schemas the website builds its types
from. They are committed: when the models in site_api/contract.py change, this test fails until the file is written again on purpose, with

    SITE_API_WRITE_SCHEMA=1 pytest tests/test_contract.py

so a change to the contract is always a visible change in review. Real responses are checked against it too.
"""

import json
import os
from datetime import timedelta
from pathlib import Path

import jsonschema
import pytest
from conftest import NOW, a_class, category, compose, guru, mudras_from_seed, picture, review

from app import models as m
from site_api.contract import compose_schema, sitemap_schema

CONTRACT = Path(__file__).parent.parent / "contract"
SCHEMA_FILE = CONTRACT / "compose.schema.json"
SCHEMAS = {"compose.schema.json": compose_schema, "sitemap.schema.json": sitemap_schema}


def _text(schema: dict) -> str:
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


@pytest.mark.parametrize("name", sorted(SCHEMAS))
def test_the_schema_file_matches_the_models(name):
    now = _text(SCHEMAS[name]())
    file = CONTRACT / name
    if os.environ.get("SITE_API_WRITE_SCHEMA") == "1" or not file.exists():
        file.write_text(now, encoding="utf-8")
    assert file.read_text(encoding="utf-8") == now, (
        "the response models changed: check the change is meant, then write the schema again "
        "(SITE_API_WRITE_SCHEMA=1 pytest tests/test_contract.py) and update studio/docs/page-composer.md")


def test_the_api_serves_the_same_schema(client):
    assert client.get("/api/compose/schema").json() == compose_schema()
    assert client.get("/api/sitemap/schema").json() == sitemap_schema()


@pytest.fixture
def site(db):
    """A little of everything, so most slot kinds appear in some response."""
    form = category(db, "bharatanatyam", "Bharatanatyam")
    teacher = guru(db, "Leela Samson", form)
    cls = a_class(db, "adavus", form=form, teacher=teacher, views=5)
    picture(db, cls, "banner")
    picture(db, cls, "cover")
    a_class(db, "margam", form=form, teacher=teacher, price=0)
    a_class(db, "summer-workshop", form=form, fmt="workshop", starts_at=NOW + timedelta(days=9))
    review(db, cls, 5, "Clear and patient.")
    mudras_from_seed(db)
    return {"class": cls, "guru": teacher}


def test_every_response_fits_the_schema(client, site):
    validator = jsonschema.Draft202012Validator(json.loads(SCHEMA_FILE.read_text(encoding="utf-8")))
    paths = ["/", "/dance-classes", "/workshops", "/gurus", "/mudras", "/about", "/contact",
             "/classes/adavus", f"/gurus/{site['guru'].id}", "/art-forms/bharatanatyam", "/mudra/pataka",
             "/mudras/asamyuta-hasta"]
    kinds = set()
    for path in paths:
        body = compose(client, path)
        errors = sorted(validator.iter_errors(body), key=lambda e: list(e.path))
        assert not errors, f"{path}: {errors[0].message} at {list(errors[0].path)}"
        for b in body["blocks"]:
            for value in b["slots"].values():
                for v in value if isinstance(value, list) else [value]:
                    kinds.add(v["kind"] if isinstance(v, dict) else "text")
    search = compose(client, "/search", q="adavus")
    assert not list(validator.iter_errors(search))
    assert {"text", "media", "cta", "card", "testimonial"} <= kinds


def test_every_object_in_a_slot_says_what_it_is(client, site):
    for path in ("/", "/classes/adavus"):
        for b in compose(client, path)["blocks"]:
            for value in b["slots"].values():
                for v in value if isinstance(value, list) else [value]:
                    assert isinstance(v, str) or "kind" in v, (path, b["block_slug"], v)


def test_unknown_fields_cannot_creep_into_the_response():
    """Every object in the schema is closed, so the website's types stay exact."""
    for schema in (compose_schema(), sitemap_schema()):
        for name, definition in schema["$defs"].items():
            if definition.get("type") == "object":
                assert definition.get("additionalProperties") is False, name
