"""Tester's findings, 2026-12-16.

- Latest has no date of its own: a class leaves Latest when it comes off the site (a separate "show until"
  could be later than the class's take-off date, where it did nothing). See also test_review3.
- What was typed is filled in again when a save didn't happen: the page says so with main[data-retry]
  (a red message, or "do that again" after confirming it's you), which admin.js reads. Bank account
  numbers are marked never to be kept.
- What already happened can't be dated in the future: when media coverage appeared, when a parcel was
  sent or delivered."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app import articles as svc
from app import publishing, sales
from app.content import ValidationError
from app.models import Shipment
from tests.conftest import make_account
from tests.test_articles import COVERAGE, MEDIA
from tests.test_review14 import boss, boss_client, heads  # noqa: F401


def test_the_latest_box_has_no_date_of_its_own(db, refs):
    from pathlib import Path
    box = (Path(__file__).resolve().parent.parent / "app" / "templates" / "_ui.html").read_text(encoding="utf-8")
    box = box[box.index("macro latest_box"):box.index("endmacro", box.index("macro latest_box"))]
    assert 'name="until"' not in box and "leaves Latest by itself when it comes off the site" in box


def test_a_page_whose_save_did_not_happen_asks_for_what_was_typed(db, refs, boss_client):
    client = boss_client
    page = client.get("/discounts/new").text
    assert "data-retry" not in page
    token = page.split('name="csrf_token" value="')[1].split('"')[0]
    again = client.post("/discounts/new", data={"csrf_token": token, "code": "TYPED77", "status": "active",
                                                "effect_type": "percent_off", "value_percent": ""}).text
    assert 'class="notice notice-error"' in again  # the save didn't happen
    assert '<main class="page" id="main" data-retry>' in again  # the red message is on this page
    assert "data-retry" not in client.get("/discounts/new").text  # shown once


def test_bank_account_numbers_are_never_kept(db, refs, boss_client):
    client = boss_client
    page = client.get(f"/people/{refs['guru']}?tab=bank").text
    for name in ("account_number", "account_number_again"):
        tag = page.split(f'name="{name}"')[1].split(">")[0]
        assert "data-no-keep" in tag


def test_media_coverage_cant_have_appeared_in_the_future(db, refs):
    editor = make_account(db, "anitha@invis.in", "admin")
    tomorrow = publishing.india_now().date() + timedelta(days=1)
    with pytest.raises(ValidationError, match="can't be in the future"):
        svc.create_article(db, editor, MEDIA, {**COVERAGE, "published_on": tomorrow.isoformat()})
    db.rollback()
    today = publishing.india_now().date().isoformat()
    assert svc.create_article(db, editor, MEDIA, {**COVERAGE, "published_on": today})


def test_a_parcel_cant_be_sent_or_delivered_in_the_future(db, refs, world):
    admin = make_account(db, "shipper@example.org", "admin")
    shipment = db.execute(select(Shipment)).scalars().first()
    today = publishing.india_now().date()
    tomorrow = today + timedelta(days=1)
    with pytest.raises(ValidationError, match="sent can't be in the future"):
        sales.update_shipment(db, admin, shipment, {"status": "shipped", "shipped_on": tomorrow})
    db.rollback()
    with pytest.raises(ValidationError, match="delivered can't be in the future"):
        sales.update_shipment(db, admin, shipment, {"status": "delivered", "shipped_on": today, "delivered_on": tomorrow})
    db.rollback()
    sales.update_shipment(db, admin, shipment, {"status": "delivered", "shipped_on": today, "delivered_on": today})
    assert db.get(Shipment, shipment.id).delivered_on == today
