"""The sixth review (2026-12-10): removing and deleting under More, an album's count without deleted
tracks, lessons and trailers, the class thumbnail, a class's two categories, tags from the old keywords,
a Sales tab by period, and the Reviews tab's waiting reviews."""

import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import items
from app.fmt import CLASS_IMAGE_ROLES, IMAGE_ROLES
from app.main import app
from app.models import Account, Item, Media, Membership, Order, OrderItem, RatingReview
from app.routes.item_tabs import sales_period
from tests.conftest import make_video
from tests.test_pages import sign_in

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "db"))
import catalogue_review  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_client():
    import tests.test_pages as pages_module
    pages_module.client = TestClient(app)
    global client
    client = pages_module.client
    yield


def _sale(db, world, number: str, days_ago: int, amount: str = "1500") -> Order:
    when = datetime.utcnow() - timedelta(days=days_ago)
    order = Order(account_id=world["customer"].id, order_number=number, status="paid", currency="INR",
                  subtotal_inr=Decimal(amount), discount_inr=0, tax_inr=0, total_inr=Decimal(amount), refunded_inr=0,
                  created_at=when, updated_at=when)
    db.add(order)
    db.flush()
    db.add(OrderItem(order_id=order.id, item_id=world["class"].id, unit_price_inr=Decimal(amount),
                     line_total_inr=Decimal(amount), tax_inr=0))
    db.commit()
    return order


def test_an_album_counts_only_its_tracks_that_are_not_deleted(db, world):
    album = world["album"]
    gone = make_video(db, "Old re-upload")
    db.get(Item, gone.id).deleted_at = datetime.utcnow()
    db.add(Membership(collection_item_id=album.id, item_id=gone.id, display_order=99))
    db.commit()
    sign_in("sudheesh@invis.in")
    shown = sum(1 for m in db.query(Membership).filter_by(collection_item_id=album.id)
                if db.get(Item, m.item_id).deleted_at is None)
    row = client.get("/music").text.split(album.title)[1].split("</tr>")[0]
    assert f"<td>{shown}</td>" in row


def test_the_class_list_counts_vimeo_lessons_only(db, world):
    cls = world["class"]
    trailer = make_video(db, "A free trailer")
    db.get(Media, trailer.id).source = "youtube"
    db.add(Membership(collection_item_id=cls.id, item_id=trailer.id, is_preview=True, display_order=50))
    db.commit()
    from app import classes as svc
    facts = svc.class_facts(db, [cls.id])[cls.id]
    assert facts.lessons == facts.videos - facts.trailers - sum(
        1 for m in db.query(Membership).filter_by(collection_item_id=cls.id)
        if (media := db.get(Media, m.item_id)) and media.source not in ("vimeo", "youtube"))
    sign_in("sudheesh@invis.in")
    assert ">Vimeo lessons<" in client.get("/classes").text


def test_a_class_calls_its_card_picture_the_class_thumbnail(db, world):
    sign_in("sudheesh@invis.in")
    page = client.get(f"/classes/{world['class'].id}?tab=images").text
    assert ">Class thumbnail<" in page and "Home page" not in page
    assert CLASS_IMAGE_ROLES["home"] == "Class thumbnail" and IMAGE_ROLES["home"] == "Thumbnail (card picture)"
    album = client.get(f"/music/{world['album'].id}?tab=images").text
    assert "Class thumbnail" not in album and "Thumbnail (card picture)" in album


def test_the_sales_tab_shows_a_period(db, world):
    _sale(db, world, "OLD-2Y", 500, "900")
    _sale(db, world, "OLD-6M", 180, "700")
    sign_in("sudheesh@invis.in")
    base = f"/classes/{world['class'].id}?tab=sales"
    every = client.get(base).text
    assert "OLD-2Y" in every and "OLD-6M" in every and "All time:" in every
    year = client.get(base + "&period=1y").text
    assert "OLD-6M" in year and "OLD-2Y" not in year and "Last 1 year:" in year
    two = client.get(base + "&period=2y").text
    assert "OLD-2Y" in two
    start = (date.today() - timedelta(days=200)).isoformat()
    custom = client.get(base + f"&period=custom&date_from={start}&date_to={date.today().isoformat()}").text
    assert "OLD-6M" in custom and "OLD-2Y" not in custom


def test_sales_periods_have_the_right_edges():
    today = date(2026, 12, 10)
    start, end, _ = sales_period("fy", today=today)
    assert start == datetime(2026, 4, 1) and end == datetime(2026, 12, 11)
    start, _, _ = sales_period("fy", today=date(2027, 2, 1))
    assert start == datetime(2026, 4, 1)
    start, _, label = sales_period("1y", today=today)
    assert start == datetime(2025, 12, 11) and label == "Last 1 year"
    assert sales_period("custom", "2026-12-01", "2026-11-01", today=today)[0] is None  # backwards: all time
    assert sales_period("nonsense", today=today)[2] == "All time"


def test_the_reviews_tab_shows_what_is_waiting(db, world):
    customer = world["customer"]
    db.add(RatingReview(item_id=world["class"].id, account_id=customer.id, rating=3, moderation_status="pending"))
    db.commit()
    sign_in("sudheesh@invis.in")
    page = client.get(f"/classes/{world['class'].id}?tab=reviews").text
    assert "Waiting for approval" in page and "2 reviews, ★ 4.0 on average" in page and "Not rated yet" in page


def test_old_keywords_become_tidy_tags():
    assert catalogue_review.keyword_tags("Kathak,  Kathak Lessons , kathak, ,Guru   Pali Chandra") == [
        "Kathak", "Kathak Lessons", "Guru Pali Chandra"]
    assert catalogue_review.keyword_tags(None) == []
    assert items.tag_slug("Guru   P. K. Narayanan") == "guru-p-k-narayanan"
    malayalam = "തെയ്യം"  # Theyyam
    assert items.tag_slug(malayalam) == malayalam and items.tag_slug("!!") == "tag"
