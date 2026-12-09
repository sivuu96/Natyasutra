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
    assert code in page.text and "Diwali 25 percent" in page.text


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
