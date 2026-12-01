"""Tests for the pure mapping rules. No database is needed.

Run from src/:  pytest db/tests -q
"""

import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import legacy_rules as r  # noqa: E402


def test_item_status_follows_the_business_mapping():
    assert r.item_status(0) == ("draft", "hidden", False)
    assert r.item_status("1") == ("published", "public", False)
    assert r.item_status(2) == ("archived", "hidden", True)


def test_programme_cost_codes():
    assert r.programme_access_model("1") == "free"
    assert r.programme_access_model(2) == "subscription"   # paid, time-limited
    assert r.programme_access_model("3") == "purchase"     # one-time
    assert r.programme_access_model("0") is None           # not for sale


def test_package_codes_and_validity_units():
    assert r.package_price_kind("f") == "fresh"
    assert r.package_price_kind("r") == "renewal"
    assert r.package_validity(0, 2) == (2, "days")
    assert r.package_validity(1, 2) == (2, "days")
    assert r.package_validity(2, 3) == (3, "months")
    assert r.package_validity(3, 1) == (1, "years")


def test_zero_or_missing_validity_is_held_not_priced():
    assert r.package_validity(0, 0) is None
    assert r.package_validity(None, 30) is None
    assert r.package_validity(3, None) is None


def test_package_status():
    assert r.package_is_active("1") == (True, True)
    assert r.package_is_active("0") == (False, True)
    assert r.package_is_active("3") == (False, False)


def test_money_treats_zero_as_no_price():
    assert r.money("0") is None
    assert r.money(0) is None
    assert r.money("400") == 400.0
    assert r.money(None) is None


def test_zero_and_placeholder_dates_are_missing():
    assert r.legacy_date("0000-00-00") is None
    assert r.legacy_date("1970-01-01") is None
    assert r.legacy_date(date(1970, 1, 1)) is None
    assert r.legacy_date(date(2020, 5, 17)) == date(2020, 5, 17)
    assert r.legacy_date("2020-05-17") == date(2020, 5, 17)
    assert r.legacy_datetime("0000-00-00 00:00:00") is None
    assert r.legacy_datetime(datetime(2020, 1, 2, 3, 4, 5)) == datetime(2020, 1, 2, 3, 4, 5)


def test_slugs_are_ascii_and_unique():
    taken: set[str] = set()
    assert r.slugify("Kathak: Intermediate!", "x") == "kathak-intermediate"
    assert r.slugify("***", "fallback-9") == "fallback-9"
    assert r.unique_slug("kathak", 7, taken) == "kathak"
    assert r.unique_slug("kathak", 8, taken) == "kathak-8"


def test_video_embeds_keep_the_player_url():
    source, ref = r.video_source('<iframe src="https://www.youtube.com/embed/abc"></iframe>')
    assert (source, ref) == ("youtube", "https://www.youtube.com/embed/abc")
    source, ref = r.video_source('<iframe src=\\"https://player.vimeo.com/video/123\\"></iframe>')
    assert (source, ref) == ("vimeo", "https://player.vimeo.com/video/123")
    assert r.video_source(None) == ("external", None)


def test_clean_html_removes_editor_markers_only():
    html = "<p xss=\"removed\">Hello <b>there</b></p>"
    assert r.clean_html(html) == "<p>Hello <b>there</b></p>"
    assert r.plain_text("<p>Hello <b>there</b></p>") == "Hello there"


def test_languages_map_to_codes():
    assert r.language_code("English") == "en"
    assert r.language_code("Malayalam") == "ml"
    assert r.language_code("Klingon") == "klingon"
