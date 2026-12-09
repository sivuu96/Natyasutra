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


# ---------- the second load (migrate_legacy_rest.py) ----------

def test_plain_urls_and_escaped_embeds_find_their_source():
    assert r.url_source("https://www.youtube.com/watch?v=VzA_06FWwZI") == (
        "youtube", "https://www.youtube.com/watch?v=VzA_06FWwZI")
    escaped = '&lt;iframe width="560" src="https://www.youtube.com/embed/abc"&gt;&lt;/iframe&gt;'
    assert r.url_source(escaped) == ("youtube", "https://www.youtube.com/embed/abc")
    assert r.url_source("http://natyasutra.subsonic.org/share/CFRcn")[0] == "external"
    assert r.url_source("") == ("external", None)
    assert r.url_source("qwerty") == ("external", None)


def test_social_types_read_from_the_urls_in_the_dump():
    assert [r.social_type(c) for c in ("1", "2", "3", "5", "9")] == ["youtube", "facebook", "x", "instagram", "other"]


def test_deduction_heads_map_to_the_three_stages():
    assert r.head_stage("n") == "off_the_top"     # gateway charge, GST, marketing
    assert r.head_stage("y") == "share"           # guru's and admin's revenue
    assert r.head_stage("g") == "from_share"      # TDS, from the guru's share
    assert r.head_stage("x") is None
    assert r.head_code("Payment Gateway Charge", 1) == "payment_gateway_charge"
    assert r.head_pays_contributor("Guru's Revenue", "share")
    assert not r.head_pays_contributor("Admin's Revenue", "share")
    assert not r.head_pays_contributor("TDS", "from_share")


def test_coupons_without_a_code_get_a_marked_one():
    assert r.coupon_code("", 7) == ("LEGACY7", True)
    assert r.coupon_code("diwali 25", 7) == ("DIWALI25", False)
    assert r.coupon_discount_type("1") == "percent" and r.coupon_discount_type("2") == "amount"
    assert r.coupon_status("2") == "archived" and r.coupon_status("0") == "paused"
    assert r.discount_status("1") == "active"
    assert r.limit_or_none("0") is None and r.limit_or_none("1") == 1


def test_review_moderation_codes():
    assert [r.review_moderation(c) for c in ("a", "p", "r", None)] == ["approved", "pending", "rejected", "pending"]


def test_music_package_validity():
    assert r.music_package_validity("0", "0") == ("purchase", None, "lifetime")
    assert r.music_package_validity("1", "3") == ("subscription", 1, "years")
    assert r.music_package_validity("1", "2") == ("subscription", 1, "months")


def test_product_sizes_are_converted():
    assert r.grams("320", "1") == 320 and r.grams("2", "2") == 2000 and r.grams("0", "1") is None
    assert r.millimetres("21", "1") == 210 and r.millimetres(None, "1") is None


def test_typed_names_match_records_despite_titles_and_dots():
    assert r.name_key("Dr. Rajashree Warrier") == r.name_key("Dr Rajashree Warrier")
    assert r.name_key("Guru Dr Pali Chandra") == r.name_key("Pali Chandra")
    assert r.name_key("Deepti Omcherry Bhalla") != r.name_key("Dr Deepti Omchery Bhalla")


def test_split_settings_that_leave_nothing_are_reported():
    assert r.split_problem(42, 100) is None                     # 4 + 18 + 20 off the top, 40 + 60 shared
    assert "122%" in r.split_problem(122, 0)                     # marketing 100% on top of the rest
    assert "0%" in r.split_problem(42, 0)


def test_feedback_and_payment_status():
    assert r.feedback_status("2021-02-22 06:55:53", None) == "deleted"
    assert r.feedback_status("0000-00-00 00:00:00", "Thanks") == "replied"
    assert r.feedback_status(None, None) == "new"
    assert r.project_payment_status("1") == "paid" and r.project_payment_status("2") == "cancelled"


def test_a_bare_file_name_is_a_file_on_the_old_server():
    # tb_music.url holds file names for almost every row; links and markup are not files.
    assert r.bare_file_name(" Sivoham.mp3 ") == "Sivoham.mp3"
    assert r.bare_file_name("Lament-to-the-Birds.mp3") == "Lament-to-the-Birds.mp3"
    assert r.bare_file_name("http://natyasutra.subsonic.org/share/CFRcn") is None
    assert r.bare_file_name("&lt;iframe src=&quot;x&quot;&gt;") is None
    assert r.bare_file_name("music/a.mp3") is None
    assert r.bare_file_name("NULL") is None and r.bare_file_name("") is None and r.bare_file_name(None) is None
    assert r.bare_file_name("no-extension") is None


def test_a_typed_teacher_field_can_name_several_people():
    assert r.typed_names("Inchakkadu Ramachandran Pillai, Kalamandalam Ratheesan, Margi Vijayakumar") == [
        "Inchakkadu Ramachandran Pillai", "Kalamandalam Ratheesan", "Margi Vijayakumar"]
    assert r.typed_names("Kalamandalam Sivan Namboodiri , Margi Sathi") == ["Kalamandalam Sivan Namboodiri", "Margi Sathi"]
    assert r.typed_names("Dr. Rajashree Warrier") == ["Dr. Rajashree Warrier"]
    assert r.typed_names(" , Dr. ,") == []
    assert r.typed_names("") == [] and r.typed_names(None) == []


def test_a_typed_name_matches_exactly_or_by_a_near_spelling_only():
    known = ["deepti omchery bhalla", "margi vijayakumar", "margi damu", "gopi", "haridas", "invis"]
    assert r.closest_name("margi vijayakumar", known) == ("margi vijayakumar", False)
    assert r.closest_name("deepti omcherry bhalla", known) == ("deepti omchery bhalla", True)
    # Different people who share a word are not matched.
    assert r.closest_name("margi sathi", known) == (None, False)
    assert r.closest_name("margi ramanunni", known) == (None, False)
    assert r.closest_name("sivan namboodiri", known) == (None, False)
    assert r.closest_name("anita ratnam", known) == (None, False)
    # Two equally close names: no guess.
    assert r.closest_name("ab", ["ac", "ad"], cutoff=0.4) == (None, False)


def test_a_plain_legacy_date_is_midnight_and_a_typed_time_is_read():
    from datetime import date, datetime, time
    assert r.legacy_datetime(date(2020, 8, 24)) == datetime(2020, 8, 24)
    assert r.legacy_datetime("2020-08-24") == datetime(2020, 8, 24)
    assert r.legacy_datetime(date(1970, 1, 1)) is None
    assert r.legacy_clock("07:00 PM") == time(19, 0)
    assert r.legacy_clock("10:00 am") == time(10, 0)
    assert r.legacy_clock("19:30") == time(19, 30)
    assert r.legacy_clock("") is None and r.legacy_clock("evening") is None


# ---------- the full export's business history (2026-12-08) ----------

def test_staff_test_accounts_are_internal():
    for email in ("someone@invis.in", "A@INVIS1.IN", "x@invis.innn"):
        assert r.is_internal_email(email)
    for email in ("meera@example.org", "someone@invis.co", None, ""):
        assert not r.is_internal_email(email)


def test_one_email_registered_twice_becomes_the_newest_record():
    aliases = r.student_aliases([
        {"id": 1, "email": "Meera@x.org", "added_on": "2020-01-01 10:00:00"},
        {"id": 2, "email": "meera@x.org ", "added_on": "2021-01-01 10:00:00"},
        {"id": 3, "email": "", "added_on": None},
        {"id": 4, "email": "", "added_on": None},
    ])
    assert aliases == {1: 2, 2: 2, 3: 3, 4: 4}


def test_order_status_gateway_and_currency():
    assert [r.order_status(c) for c in (1, 2, 3, 4, 5, 6)] == [
        "abandoned", "abandoned", "paid", "failed", "abandoned", "refunded"]
    assert r.order_status(9) is None
    assert r.order_gateway("pm", None) == "payumoney"
    assert r.order_gateway("pp", 3) == "razorpay"
    assert r.order_gateway("BT", None) == "bank_transfer"
    assert r.order_gateway("", None) == "free"
    assert r.order_currency("pp") == "USD" and r.order_currency("pm") == "INR"


def test_a_workshop_payment_is_a_fee():
    assert r.payout_kind(2) == "workshop_fee"
    assert r.payout_kind("0") == r.payout_kind(1) == "sales_share"
