"""Twelfth review (2026-12-12): the Tags box, typed sales dates, old reviews' lost emojis, art form quotes in
their own tab, programmes laid out as art forms, music albums under Free, the Sales tab of free albums,
track lengths, Beyond Dance series made free, one biography text with pictures, credits by kind, and
customer filters about buying."""

import importlib.util
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from app import artforms, fmt, items, people, perms, pricing, reports
from app.content import ValidationError
from app.models import (
    AccountRole, Collection, Contributor, ContributorPicture, ContributorProfile, DimClassArea, DimLevel,
    Entitlement, Item, ItemContributor, Media, Membership, Order, OrderItem, RatingReview,
)
from app.routes.item_tabs import sales_period
from tests.conftest import make_account, make_class, make_collection, make_video
from tests.test_review3 import admin, client, csrf  # noqa: F401
from tests.test_review12 import _artist, _kathak


def _sale(db, account, item, number, currency="INR", status="paid", days_ago=1):
    when = datetime.utcnow() - timedelta(days=days_ago)
    order = Order(account_id=account.id, order_number=number, status=status, currency=currency,
                  subtotal_inr=Decimal("100"), discount_inr=0, tax_inr=0, total_inr=Decimal("100"), refunded_inr=0,
                  created_at=when, updated_at=when)
    db.add(order)
    db.flush()
    db.add(OrderItem(order_id=order.id, item_id=item.id, unit_price_inr=Decimal("100"),
                     line_total_inr=Decimal("100"), tax_inr=0))
    db.commit()
    return order


# ---------- 2. the Tags box is a text box like the description ----------

def test_the_tags_box_is_as_big_as_the_description_for_search_engines(db, refs, admin, client):
    page = client.get(f"/people/{refs['guru']}?tab=profile").text
    assert '<textarea id="seo-tags" name="tags" rows="2"' in page


# ---------- 3. typed dates are used whatever Period says ----------

def test_typed_dates_are_used_even_when_period_was_left_on_all_time(db, refs, admin, client):
    today = date(2026, 12, 12)
    assert reports.chosen_dates(None, None, today) is None
    assert reports.chosen_dates(date(2026, 11, 1), None, today) == (date(2026, 11, 1), today)
    assert reports.chosen_dates(None, date(2026, 11, 5), today) == (date(2026, 11, 5), date(2026, 11, 5))
    assert reports.chosen_dates(date(2026, 12, 1), date(2026, 11, 1), today) == (date(2026, 11, 1), date(2026, 12, 1))
    start, end, label = sales_period("custom", "2026-11-01", "", today=today)
    assert start == datetime(2026, 11, 1) and end == datetime(2026, 12, 13)

    cls = make_class(db, admin, "Kathak Dates")
    customer = make_account(db, "buyer@example.com", "customer")
    _sale(db, customer, cls, "N-OLD", days_ago=400)
    _sale(db, customer, cls, "N-NEW", days_ago=2)
    day = (datetime.utcnow() - timedelta(days=5)).date().isoformat()
    page = client.get(f"/classes/{cls.id}?tab=sales&period=all&date_from={day}&date_to=").text
    assert "N-NEW" in page and "N-OLD" not in page and ": 1 sold" in page
    assert '<option value="custom" selected>' in page

    insights = client.get(f"/insights/sales?period=this_month&date_from=2026-01-01&date_to=2026-01-31").text
    assert "01 Jan 2026 – 31 Jan 2026" in insights


# ---------- 4. old reviews' lost emojis ----------

def _fix_script():
    path = Path(__file__).resolve().parents[2] / "db" / "fixes" / "twelfth_review.py"
    spec = importlib.util.spec_from_file_location("twelfth_review", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_runs_of_question_marks_are_taken_out_of_old_reviews_only(db, refs, admin):
    fix = _fix_script()
    assert fix.cleaned("A wonderful advice. ????????????") == "A wonderful advice."
    assert fix.cleaned("Is this the best? Yes ??") == "Is this the best? Yes"
    customer = make_account(db, "fan@example.com", "customer")
    cls = make_class(db, admin, "Odissi Basics")
    old = RatingReview(account_id=customer.id, item_id=cls.id, rating=5, review_text="Lovely ????", legacy_id=7,
                       moderation_status="approved")
    new = RatingReview(account_id=admin.id, item_id=cls.id, rating=5, review_text="Why?? 🙏", moderation_status="pending")
    db.add_all([old, new])
    db.commit()
    assert fix.reviews(db, admin, apply=False) == 1
    assert fix.reviews(db, admin, apply=True) == 1
    db.expire_all()
    assert db.get(RatingReview, old.id).review_text == "Lovely"
    assert db.get(RatingReview, new.id).review_text == "Why?? 🙏"  # a new review keeps exactly what was typed


# ---------- 5. quotes on their own tab ----------

def test_quotes_have_their_own_tab_with_add_edit_order_and_remove(db, refs, admin, client):
    kathak = _kathak(db, refs)
    pali, rani = _artist(db, refs, "Pali Chandra", kathak.id), _artist(db, refs, "Rani Karna", kathak.id)
    gurus = client.get(f"/art-forms/{kathak.id}?tab=gurus").text
    assert "Quote <span" not in gurus and "?tab=quotes" in gurus  # no quote forms on the Artists tab
    page = client.get(f"/art-forms/{kathak.id}?tab=quotes").text
    assert "No quotes yet." in page and "Add a quote" in page
    for person, text in ((pali, "A prayer in motion."), (rani, "Every step tells a story.")):
        client.post(f"/art-forms/{kathak.id}/quotes/0", data={"csrf_token": csrf(page), "contributor_id": person.id,
                                                             "quote": text, "picture": ""})
    db.expire_all()
    assert [p.display_name for _, p in artforms.shown_quotes(db, kathak.id)] == ["Pali Chandra", "Rani Karna"]
    page = client.get(f"/art-forms/{kathak.id}?tab=quotes").text
    assert "Add a quote" not in page  # everyone is quoted
    client.post(f"/art-forms/{kathak.id}/quotes/{rani.id}/move", data={"csrf_token": csrf(page), "direction": "up"})
    db.expire_all()
    assert [p.display_name for _, p in artforms.shown_quotes(db, kathak.id)] == ["Rani Karna", "Pali Chandra"]
    edit = client.get(f"/art-forms/{kathak.id}?tab=quotes&edit={pali.id}").text
    assert "s quote</h3>" in edit and "A prayer in motion." in edit
    client.post(f"/art-forms/{kathak.id}/quotes/{pali.id}", data={"csrf_token": csrf(edit), "quote": "Changed.",
                                                                  "picture": ""})
    db.expire_all()
    shown = artforms.shown_quotes(db, kathak.id)
    assert [(q.quote_text, p.display_name) for q, p in shown] == [("Every step tells a story.", "Rani Karna"),
                                                                 ("Changed.", "Pali Chandra")]  # order kept
    client.post(f"/art-forms/{kathak.id}/quotes/{rani.id}/remove", data={"csrf_token": csrf(edit)})
    db.expire_all()
    assert [p.display_name for _, p in artforms.shown_quotes(db, kathak.id)] == ["Pali Chandra"]


# ---------- 6. programmes laid out as art forms ----------

def test_a_programme_has_pictures_live_classes_and_history_tabs(db, refs, admin, client):
    level = db.get(DimLevel, refs["level"])
    page = client.get(f"/programmes/{level.id}").text
    for tab in ("Details and page text", "Pictures", "Live classes", "History"):
        assert tab in page
    page_item = artforms.programme_page(db, level.id)
    assert page_item is not None and page_item.status == "published"
    client.get(f"/programmes/{level.id}?tab=images")
    assert db.query(Collection).filter_by(level_id=level.id, kind="category").count() == 1  # made once
    assert items.item_url(db, page_item) == f"/programmes/{level.id}"
    pictures = client.get(f"/programmes/{level.id}?tab=images").text
    assert "Add an image" in pictures
    response = client.post(f"/items/{page_item.id}/images/add", data={
        "csrf_token": csrf(pictures), "role": "cover", "url": "https://img.example/b.jpg", "alt_text": "Dancers"},
        follow_redirects=False)
    assert response.headers["location"].startswith(f"/programmes/{level.id}?tab=images")
    assert "img.example/b.jpg" in client.get(f"/programmes/{level.id}?tab=images").text
    client.post(f"/programmes/{level.id}", data={"csrf_token": csrf(pictures), "label": "Beginners", "slug": "",
                                                "description": "", "sort_order": "0", "is_active": "1"})
    assert "changed label" in client.get(f"/programmes/{level.id}?tab=history").text
    assert f"/collections/{page_item.id}" not in client.get("/collections?kind=category").text  # edited here only
    assert "Live classes" in client.get(f"/programmes/{level.id}?tab=classes").text


# ---------- 7. Music waits for music classes; albums under Free ----------

def test_the_music_group_shows_only_once_music_classes_are_switched_on(db, refs):
    everything = set(perms.PERMISSIONS)
    on = perms.visible_nav(everything, [("dance", "Dance classes", "classes", "Dance"),
                                        ("music", "Music classes", "classes", "Music")])
    off = perms.visible_nav(everything, [("dance", "Dance classes", "classes", "Dance")])
    assert "Music" in [t for t, _ in on] and "Music" not in [t for t, _ in off]
    free = dict(off)["Free"]
    albums = next(link for link in free if link.path == "/free/albums")
    assert [c.path for c in albums.children] == ["/music/categories"]
    assert "/music" not in perms.nav_paths(off)


def test_an_album_has_a_sales_tab_only_if_it_was_ever_sold(db, refs, admin, client):
    sold, never = make_collection(db, admin, "album", "Narayaneeyam"), make_collection(db, admin, "album", "Fresh")
    customer = make_account(db, "listener@example.com", "customer")
    _sale(db, customer, sold, "A-1")
    assert "tab=sales" in client.get(f"/music/{sold.id}").text
    page = client.get(f"/music/{never.id}").text
    assert "tab=sales" not in page and "Free music albums" in page
    assert "Sold" not in client.get(f"/music/{never.id}?tab=sales").text  # falls back to Details


# ---------- 9. track lengths ----------

def test_album_table_shows_tracks_and_their_total_length(db, refs, admin, client):
    album = make_collection(db, admin, "album", "Ragas")
    for n, seconds in enumerate((275, 3600, None)):
        track = make_video(db, f"Track {n}")
        db.get(Media, track.id).duration_s = seconds
        db.add(Membership(collection_item_id=album.id, item_id=track.id, display_order=n))
    db.commit()
    assert items.album_facts(db, [album.id])[album.id] == (3, 2, 3875)
    row = client.get("/free/albums").text.split("Ragas")[1].split("</tr>")[0]
    assert '<td class="num">3</td>' in row and "1:04:35" in row and "(2 of 3 tracks)" in row
    assert fmt.length(275) == "4:35" and fmt.parse_length("4:35") == 275 and fmt.parse_length("1:02:09") == 3729
    with pytest.raises(ValueError):
        fmt.parse_length("4:75")


def test_a_track_length_is_typed_as_minutes_and_seconds(db, refs, admin, client):
    track = make_video(db, "Thodayam")
    page = client.get(f"/media/{track.id}").text
    assert 'placeholder="4:35"' in page
    client.post(f"/media/{track.id}", data={"csrf_token": csrf(page), "title": "Thodayam", "media_type": "video",
                                           "source": "vimeo", "external_ref": "https://player.vimeo.com/video/1",
                                           "duration_s": "6:05"})
    db.expire_all()
    assert db.get(Media, track.id).duration_s == 365
    assert 'value="6:05"' in client.get(f"/media/{track.id}").text
    bad = client.post(f"/media/{track.id}", data={"csrf_token": csrf(page), "title": "Thodayam",
                                                 "media_type": "video", "source": "vimeo",
                                                 "external_ref": "https://player.vimeo.com/video/1",
                                                 "duration_s": "six"})
    assert "such as 4:35" in bad.text


# ---------- 7 and 10. the data script ----------

def test_the_script_makes_albums_free_and_not_live_and_beyond_dance_series_free(db, refs, admin):
    fix = _fix_script()
    culture = DimClassArea(code="culture", label="Beyond Dance", short_label="Beyond Dance",
                           category_domain="culture", category_label="Topic", sort_order=3)
    db.add(culture)
    db.commit()
    paid = make_collection(db, admin, "album", "Paid Live")
    pricing.set_price(db, paid, admin, {"access": "subscription", "price": "99", "period_value": "1",
                                        "period_unit": "years"})
    db.get(Item, paid.id).status = "published"
    removed = make_collection(db, admin, "album", "Removed One")
    db.get(Item, removed.id).status = "archived"
    series, live = make_class(db, admin, "Baul Music"), make_class(db, admin, "Live Series")
    for s in (series, live):
        db.get(Collection, s.id).area_id = culture.id
        pricing.set_price(db, s, admin, {"access": "pay_once", "price": "100"})
    db.get(Item, live.id).status = "published"
    db.commit()
    assert fix.albums(db, admin, apply=True) == 1 and fix.beyond_dance(db, admin, apply=True) == 1
    db.expire_all()
    assert db.get(Item, paid.id).status == "draft" and pricing.fresh_price(db, paid.id).access_model == "free"
    assert db.get(Item, removed.id).status == "archived" and pricing.fresh_price(db, removed.id) is None
    assert pricing.fresh_price(db, series.id).access_model == "free" and db.get(Item, series.id).status == "draft"
    assert pricing.fresh_price(db, live.id).access_model != "free"  # only series not on the site
    assert len(pricing.price_history(db, paid.id)) == 2  # the old price is kept
    assert fix.albums(db, admin, apply=False) == 0 and fix.beyond_dance(db, admin, apply=False) == 0


# ---------- 11. one biography text, and pictures ----------

def test_a_biography_is_one_text_and_pictures_are_listed_in_order(db, refs, admin, client):
    guru = refs["guru"]
    page = client.get(f"/people/{guru}?tab=biography").text
    assert "Add a section" not in page and 'name="biography"' in page
    client.post(f"/people/{guru}/biography", data={"csrf_token": csrf(page),
                                                   "biography": "<h2>Early life</h2><p>Born in Thrissur.</p>"})
    for url in ("https://img.example/1.jpg", "https://img.example/2.jpg"):
        client.post(f"/people/{guru}/pictures/add", data={"csrf_token": csrf(page), "picture": url, "alt_text": "On stage"})
    db.expire_all()
    assert db.get(ContributorProfile, guru).biography == "<h2>Early life</h2><p>Born in Thrissur.</p>"
    pics = people.pictures_of(db, guru)
    assert [p.image_key for p in pics] == ["https://img.example/1.jpg", "https://img.example/2.jpg"]
    client.post(f"/people/{guru}/pictures/{pics[1].id}/move", data={"csrf_token": csrf(page), "direction": "up"})
    db.expire_all()
    assert [p.image_key for p in people.pictures_of(db, guru)][0] == "https://img.example/2.jpg"
    client.post(f"/people/{guru}/pictures/{pics[0].id}/remove", data={"csrf_token": csrf(page)})
    db.expire_all()
    assert [p.image_key for p in people.pictures_of(db, guru)] == ["https://img.example/2.jpg"]
    assert "Born in Thrissur." in client.get(f"/people/{guru}?tab=biography").text


# ---------- 12. credited on, by kind ----------

def test_credits_are_grouped_so_a_workshop_is_not_shown_as_a_class(db, refs, admin, client):
    guru = refs["guru"]
    cls, workshop = make_class(db, admin, "Navarasa"), make_class(db, admin, "KATHA")
    db.get(Collection, workshop.id).format = "workshop"
    album = make_collection(db, admin, "album", "Narayaneeyam")
    for item in (cls, workshop, album):
        db.add(ItemContributor(item_id=item.id, contributor_id=guru, role_id=refs["primary"]))
    db.commit()
    groups = dict(people.credited_groups(db, guru))
    assert [i.title for i, _, _ in groups["Classes"]] == ["Navarasa"]
    assert [(i.title, what) for i, _, what in groups["Workshops and webinars"]] == [("KATHA", "Workshop")]
    assert [i.title for i, _, _ in groups["Music albums"]] == ["Narayaneeyam"]
    page = client.get(f"/people/{guru}?tab=work").text
    assert page.index("Workshops and webinars") < page.index("KATHA") and "Music albums" in page


# ---------- 13. customer filters about buying ----------

def test_customers_can_be_filtered_by_what_they_bought_and_where_they_paid(db, refs, admin, client):
    cls = make_class(db, admin, "Bharatanatyam")
    now = datetime.utcnow()
    names = ("current", "ending", "lapsed", "never", "unfinished", "abroad")
    c = {n: make_account(db, f"{n}@example.com", "customer", status="pending") for n in names}
    _sale(db, c["current"], cls, "O-1")
    _sale(db, c["ending"], cls, "O-2")
    _sale(db, c["lapsed"], cls, "O-3")
    _sale(db, c["unfinished"], cls, "O-4", status="pending")
    _sale(db, c["abroad"], cls, "O-5", currency="USD")
    for n, end in (("current", None), ("ending", now + timedelta(days=10)), ("lapsed", now - timedelta(days=5))):
        db.add(Entitlement(account_id=c[n].id, item_id=cls.id, access_start=now - timedelta(days=60), access_end=end,
                           status="active" if n != "lapsed" else "expired"))
    db.commit()

    def shown(**filters):
        return {a.email.split("@")[0] for a, _ in db.execute(people.customers_query(**filters)).all()} & set(names)
    assert shown(buying="access_now") == {"current", "ending"}
    assert shown(buying="ending") == {"ending"}
    assert shown(buying="lapsed") == {"lapsed"}
    assert shown(buying="never") == {"never", "unfinished"}
    assert shown(buying="unfinished") == {"unfinished"}
    assert shown(paid_in="usd") == {"abroad"}
    assert shown(paid_in="inr") == {"current", "ending", "lapsed"}
    page = client.get("/customers?buying=lapsed").text
    assert "lapsed@example.com" in page and "current@example.com" not in page and "Had access, ended" in page
