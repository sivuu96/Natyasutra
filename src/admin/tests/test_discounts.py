"""The discount screens: a discount opens with its code, items and customers, and its rules can be changed."""

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import mailer
from app.main import app
from app.models import Discount, DiscountCode, DiscountItem


@pytest.fixture(autouse=True)
def fresh_client():
    global client
    client = TestClient(app)
    yield


def csrf_from(text: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', text).group(1)


def sign_in(email: str) -> None:
    client.post("/login", data={"email": email, "csrf_token": csrf_from(client.get("/login").text)})
    pin = [p for to, p in mailer._outbox if to == email][-1]
    client.post("/login/code", data={"pin": pin, "csrf_token": csrf_from(client.get("/login/code").text)})


def test_a_discount_page_shows_its_code_and_items(db, world):
    sign_in("sudheesh@invis.in")
    discount = db.execute(select(Discount).where(Discount.name == "Diwali 25 percent")).scalar_one()
    code = db.execute(select(DiscountCode.code).where(DiscountCode.discount_id == discount.id)).scalar_one()
    page = client.get(f"/discounts/{discount.id}")
    assert page.status_code == 200
    assert f"<h1>{code}</h1>" in page.text  # known by its code (2026-12-13)


def test_an_item_can_be_added_to_and_removed_from_a_discount(db, world):
    sign_in("sudheesh@invis.in")
    discount = db.execute(select(Discount).where(Discount.name == "Diwali 25 percent")).scalar_one()
    item = world["class"]
    token = csrf_from(client.get(f"/discounts/{discount.id}").text)
    client.post(f"/discounts/{discount.id}/items/add", data={"csrf_token": token, "item_id": str(item.id)})
    assert db.get(DiscountItem, (discount.id, item.id)) is not None
    token = csrf_from(client.get(f"/discounts/{discount.id}").text)
    client.post(f"/discounts/{discount.id}/items/remove", data={"csrf_token": token, "item_id": str(item.id)})
    db.expire_all()
    assert db.get(DiscountItem, (discount.id, item.id)) is None


def _diwali(db):
    return db.execute(select(Discount).where(Discount.name == "Diwali 25 percent")).scalar_one()


def _post(path, data):
    token = csrf_from(client.get(path.rsplit("/", 2)[0]).text)
    return client.post(path, data={"csrf_token": token, **data})


def test_the_cart_minimums_in_dollars_and_different_items_are_saved(db, world):
    sign_in("sudheesh@invis.in")
    discount = _diwali(db)
    page = client.get(f"/discounts/{discount.id}").text
    assert 'name="min_order_usd"' in page and 'name="min_distinct_items"' in page
    form = {"csrf_token": csrf_from(page), "name": discount.name, "status": "active", "effect_type": "percent_off",
            "value_percent": "25", "valid_from": "2026-10-01T00:00", "stacking": "alone", "priority": "100",
            "item_scope": "listed_items", "applies_to_price_kind": "fresh", "max_per_order": "1",
            "code": "DIWALI25", "min_order_usd": "40", "min_distinct_items": "3"}
    client.post(f"/discounts/{discount.id}", data=form)
    db.expire_all()
    assert float(discount.min_order_usd) == 40 and discount.min_distinct_items == 3


def test_a_category_can_be_covered_left_out_and_removed(db, world):
    from app.models import DimCategory, DiscountCategory
    sign_in("sudheesh@invis.in")
    discount, kathak = _diwali(db), db.execute(select(DimCategory).where(DimCategory.label == "Kathak")).scalar_one()
    _post(f"/discounts/{discount.id}/categories/add", {"category_id": str(kathak.id), "mode": "include"})
    assert db.get(DiscountCategory, (discount.id, kathak.id)).mode == "include"
    assert "Covers: Kathak" in client.get(f"/discounts/{discount.id}").text
    _post(f"/discounts/{discount.id}/categories/add", {"category_id": str(kathak.id), "mode": "exclude"})
    db.expire_all()
    assert db.get(DiscountCategory, (discount.id, kathak.id)).mode == "exclude"
    _post(f"/discounts/{discount.id}/categories/remove", {"category_id": str(kathak.id)})
    db.expire_all()
    assert db.get(DiscountCategory, (discount.id, kathak.id)) is None


def test_customer_rules_are_added_checked_and_removed(db, world):
    from app.models import DimCountry, DimIntentDimension, DiscountAudience
    db.add(DimCountry(alpha_2="IN", name="India"))
    db.add(DimIntentDimension(code="dance_form", name="Dance form"))
    db.commit()
    sign_in("sudheesh@invis.in")
    discount, item = _diwali(db), world["class"]
    base = f"/discounts/{discount.id}/audience/add"
    _post(base, {"rule": "new_customer"})
    _post(base, {"rule": "has_purchased_item", "item_id": str(item.id)})
    _post(base, {"rule": "profile_interest", "dimension_code": "dance_form", "value": "Mohiniyattam"})
    _post(base, {"rule": "learning_state", "state": "curious"})
    _post(base, {"rule": "country", "country": "in"})
    rules = {(r.rule, r.item_id, r.dimension_code, r.value_code) for r in
             db.execute(select(DiscountAudience).where(DiscountAudience.discount_id == discount.id)).scalars()}
    assert rules == {("new_customer", None, None, None), ("has_purchased_item", item.id, None, None),
                     ("profile_interest", None, "dance_form", "mohiniyattam"),
                     ("learning_state", None, "learning_state", "curious"), ("country", None, "country", "IN")}
    page = client.get(f"/discounts/{discount.id}").text
    assert f"Has bought {item.title}" in page and "In India" in page and "Interest in Dance form: mohiniyattam" in page

    # Rules that can't hold together, or that lack what they need, are refused.
    _post(base, {"rule": "returning_customer"})
    _post(base, {"rule": "has_not_purchased_item", "item_id": str(item.id)})
    _post(base, {"rule": "country"})
    db.expire_all()
    assert db.execute(select(DiscountAudience).where(DiscountAudience.discount_id == discount.id)).scalars() \
        .all().__len__() == 5

    rule_id = db.execute(select(DiscountAudience.id).where(DiscountAudience.rule == "country")).scalar_one()
    _post(f"/discounts/{discount.id}/audience/remove", {"rule_id": str(rule_id)})
    db.expire_all()
    assert db.get(DiscountAudience, rule_id) is None


def test_a_time_window_is_added_checked_and_removed(db, world):
    from datetime import time
    from app.models import DiscountWindow
    sign_in("sudheesh@invis.in")
    discount = _diwali(db)
    token = csrf_from(client.get(f"/discounts/{discount.id}").text)
    client.post(f"/discounts/{discount.id}/windows/add",
                data={"csrf_token": token, "day": ["1", "2", "4", "8", "16"], "start": "18:00", "end": "21:00"})
    window = db.execute(select(DiscountWindow).where(DiscountWindow.discount_id == discount.id)).scalar_one()
    assert (window.weekdays, window.start_time, window.end_time) == (31, time(18), time(21))
    assert "Mon, Tue, Wed, Thu, Fri, 18:00 to 21:00" in client.get(f"/discounts/{discount.id}").text
    # An end before the start, or no day, is refused.
    _post(f"/discounts/{discount.id}/windows/add", {"day": "64", "start": "22:00", "end": "02:00"})
    _post(f"/discounts/{discount.id}/windows/add", {"start": "10:00", "end": "12:00"})
    db.expire_all()
    assert len(db.execute(select(DiscountWindow).where(DiscountWindow.discount_id == discount.id)).all()) == 1
    window_id = window.id
    _post(f"/discounts/{discount.id}/windows/remove", {"window_id": str(window_id)})
    db.expire_all()
    assert db.get(DiscountWindow, window_id) is None


def test_old_coupon_addresses_go_to_the_discounts(db, world):
    sign_in("sudheesh@invis.in")
    for old in ("/coupons", "/coupons/5", "/coupons/new"):
        page = client.get(old, follow_redirects=False)
        assert page.status_code == 303 and page.headers["location"] == "/discounts", old
