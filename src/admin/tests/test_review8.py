"""The class form review of 2026-12-08: lists put in order by dragging (or arrows) without reloading
the page, workshop-only fields hidden on a class, and a renewal with its own period."""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import classes as svc
from app import pricing, sales
from app.content import ValidationError, move_in
from app.main import app
from app.models import Collection, Entitlement, Membership, OrderItem, Price
from tests.conftest import make_video
from tests.test_pages import csrf_from, sign_in


@pytest.fixture(autouse=True)
def fresh_client():
    import tests.test_pages as pages_module
    pages_module.client = TestClient(app)
    global client
    client = pages_module.client
    yield


# ---------- putting a list in order ----------

def test_a_row_moves_up_down_or_to_the_place_it_was_dragged_to():
    rows = ["a", "b", "c", "d"]
    assert move_in(rows, 3, "1") == 0 and rows == ["d", "a", "b", "c"]
    assert move_in(rows, 0, "down") == 1 and rows == ["a", "d", "b", "c"]
    assert move_in(rows, 0, "up") is None and rows == ["a", "d", "b", "c"]  # already first
    assert move_in(rows, 1, "99") == 3 and rows == ["a", "b", "c", "d"]  # past the end: last
    assert move_in(rows, 2, "3") is None  # where it is already
    with pytest.raises(ValidationError, match="Unknown move"):
        move_in(rows, 0, "sideways")
    with pytest.raises(ValidationError, match="not in here"):
        move_in(rows, None, "up")


def _order(db, class_id):
    db.expire_all()
    return [m.item_id for m in db.execute(select(Membership).where(Membership.collection_item_id == class_id)
                                          .order_by(Membership.display_order)).scalars()]


def test_dragging_a_video_saves_its_place_without_reloading_the_page(db, world):
    cls = world["class"]
    for title in ("Lesson two", "Lesson three"):
        svc.add_video(db, cls, make_video(db, title).id, world["admin"])
    first, second, third = _order(db, cls.id)
    sign_in("sudheesh@invis.in")
    token = csrf_from(client.get(f"/classes/{cls.id}?tab=videos").text)
    answer = client.post(f"/classes/{cls.id}/videos/{third}/move", data={"csrf_token": token, "direction": "1"},
                         headers={"X-Natya-Fetch": "1"}, follow_redirects=False)
    assert answer.status_code == 200 and answer.json()["ok"] is True
    assert _order(db, cls.id) == [third, first, second]
    wrong = client.post(f"/classes/{cls.id}/videos/999999/move", data={"csrf_token": token, "direction": "1"},
                        headers={"X-Natya-Fetch": "1"}, follow_redirects=False)
    assert wrong.status_code == 400 and "not in this class" in wrong.json()["message"]
    # the arrows still work as plain buttons, without the page's script
    plain = client.post(f"/classes/{cls.id}/videos/{third}/move", data={"csrf_token": token, "direction": "down"},
                        follow_redirects=False)
    assert plain.status_code in (302, 303) and _order(db, cls.id) == [first, third, second]


def test_every_ordered_list_has_both_arrows_and_is_marked_for_dragging(db, world):
    sign_in("sudheesh@invis.in")
    page = client.get(f"/classes/{world['class'].id}?tab=videos").text
    assert "data-reorder" in page and 'class="btn move-up"' in page and 'class="btn move-down"' in page
    assert "disabled" not in page.split("Videos in this class")[1].split("Add a video")[0]


# ---------- a class is not a workshop ----------

def _details(cls, **changes):
    form = {"title": cls.title, "visibility": "public", "format": "class"}
    form.update(changes)
    return form


def test_a_class_has_no_way_of_attending_venue_or_dates(db, world):
    cls = world["class"]
    svc.update_details(db, cls, world["admin"], _details(cls, format="workshop", delivery_mode="in_person",
                                                          venue="Natya hall"))
    collection = db.get(Collection, cls.id)
    assert (collection.delivery_mode, collection.venue) == ("in_person", "Natya hall")
    sign_in("sudheesh@invis.in")
    page = client.get(f"/classes/{cls.id}?tab=details").text
    assert "Workshop dates" in page and "data-event-only hidden" not in page
    svc.update_details(db, cls, world["admin"], _details(cls, delivery_mode="in_person", venue="Natya hall"))
    db.refresh(collection)
    assert (collection.format, collection.delivery_mode, collection.venue) == ("class", None, None)
    page = client.get(f"/classes/{cls.id}?tab=details").text
    assert "Workshop dates" not in page and "Live class dates" not in page
    assert page.count("data-event-only hidden") == 2


# ---------- a renewal with its own period ----------

def test_a_renewal_can_last_longer_than_the_first_purchase(db, world):
    cls, boss = world["class"], world["boss"]
    svc.set_price(db, cls, boss, {"access": "subscription", "price": "1500", "period_value": "1", "period_unit": "years",
                                  "renewal_price": "1000", "renewal_period_value": "4", "renewal_period_unit": "years"})
    renewal = next(p for p in svc.active_prices(db, cls.id) if p.price_kind == "renewal")
    assert (renewal.validity_value, renewal.validity_unit) == (4, "years")
    assert svc.price_summary(db, cls.id) == "₹1,500 for 1 year, renew for ₹1,000 for 4 years"
    sign_in("sudheesh@invis.in")
    page = client.get(f"/classes/{cls.id}?tab=pricing").text
    assert 'id="renewal_period_value" name="renewal_period_value"' in page and 'value="4"' in page
    # left empty, a renewal lasts as long as the first purchase
    svc.set_price(db, cls, boss, {"access": "subscription", "price": "1500", "period_value": "1", "period_unit": "years",
                                  "renewal_price": "1000", "renewal_period_value": ""})
    renewal = next(p for p in svc.active_prices(db, cls.id) if p.price_kind == "renewal")
    assert (renewal.validity_value, renewal.validity_unit) == (1, "years")
    assert svc.price_summary(db, cls.id) == "₹1,500 for 1 year, renew for ₹1,000"
    with pytest.raises(ValidationError, match="renewal lasts"):
        svc.set_price(db, cls, boss, {"access": "subscription", "price": "1500", "period_value": "1",
                                      "period_unit": "years", "renewal_price": "1000", "renewal_period_value": "x"})


def test_pay_once_has_no_period_and_no_renewal(db, world):
    cls, boss = world["class"], world["boss"]
    svc.set_price(db, cls, boss, {"access": "pay_once", "price": "2000", "period_value": "3", "period_unit": "days",
                                  "renewal_price": "500"})
    prices = svc.active_prices(db, cls.id)
    assert [p.price_kind for p in prices] == ["fresh"] and prices[0].validity_unit == "lifetime"
    sign_in("sudheesh@invis.in")
    page = client.get(f"/classes/{cls.id}?tab=pricing").text
    assert "data-access-period hidden" in page and "Access lasts" in page


# ---------- a workshop's ticket (028, 2026-12-09) ----------

def _workshop(db, world, ends_in_days: int):
    cls = world["class"]
    collection = db.get(Collection, cls.id)
    collection.format = "workshop"
    collection.starts_at = datetime.utcnow() + timedelta(days=ends_in_days - 1)
    collection.ends_at = datetime.utcnow() + timedelta(days=ends_in_days)
    db.commit()
    return cls, collection


def test_only_a_workshop_or_webinar_is_sold_as_a_ticket(db, world):
    cls, boss = world["class"], world["boss"]
    with pytest.raises(ValidationError, match="workshop or a webinar"):
        svc.set_price(db, cls, boss, {"access": "ticket", "price": "3000"})
    sign_in("sudheesh@invis.in")
    assert "Pay to attend" not in client.get(f"/classes/{cls.id}?tab=pricing").text
    _workshop(db, world, 10)
    svc.set_price(db, cls, boss, {"access": "ticket", "price": "6000", "price_usd": "85", "recordings": "life"})
    assert svc.price_summary(db, cls.id) == "Ticket ₹6,000 or $85, recordings for life"
    page = client.get(f"/classes/{cls.id}?tab=pricing").text
    assert 'value="ticket" checked' in page and "after the workshop ends" in page
    svc.set_price(db, cls, boss, {"access": "ticket", "price": "6000", "recordings": "period",
                                  "recordings_value": "30", "recordings_unit": "days"})
    assert svc.price_summary(db, cls.id) == "Ticket ₹6,000, recordings for 30 days after"
    with pytest.raises(ValidationError, match="how long the recordings last"):
        svc.set_price(db, cls, boss, {"access": "ticket", "price": "6000", "recordings": "period"})


def _bought(db, world):
    order = sales.record_offline_sale(db, world["admin"], {"email": world["customer"].email, "item_id": world["class"].id,
                                                           "price_kind": "fresh", "currency": "INR", "amount": None,
                                                           "reference": "UTR9", "free": False})
    return db.execute(select(Entitlement).join(OrderItem, OrderItem.id == Entitlement.order_item_id)
                      .where(OrderItem.order_id == order.id)).scalars().one()


def test_a_ticket_gives_the_recordings_for_its_period_after_the_workshop(db, world):
    cls, collection = _workshop(db, world, 10)
    svc.set_price(db, cls, world["boss"], {"access": "ticket", "price": "6000", "recordings": "period",
                                           "recordings_value": "30", "recordings_unit": "days"})
    ahead = _bought(db, world)
    assert abs(ahead.access_end - (collection.ends_at + timedelta(days=30))) < timedelta(seconds=5)
    collection.starts_at, collection.ends_at = datetime(2022, 1, 28), datetime(2022, 1, 29)  # long over
    db.commit()
    late = _bought(db, world)
    assert abs(late.access_end - (datetime.utcnow() + timedelta(days=30))) < timedelta(minutes=1)
    svc.set_price(db, cls, world["boss"], {"access": "ticket", "price": "6000", "recordings": "life"})
    assert _bought(db, world).access_end is None


def test_a_period_never_set_is_not_shown_as_a_month(db, world):
    price = Price(item_id=world["class"].id, access_model="subscription", price_kind="fresh", price_inr=6000,
                  is_active=False)
    assert pricing.price_text(price) == "₹6,000 for a period not set yet"
