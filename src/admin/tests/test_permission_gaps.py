"""Permission gaps closed on 2026-12-10: an admin with no policy can only look, and changing a customer's email
(or vouching for it), marking an order paid (or recording a free sale), and giving or taking access are
sensitive: a policy must include them, and the admin confirms it's them first."""

import re
import time

import pytest
from fastapi.testclient import TestClient

from app import perms
from app.main import app
from app.models import Account
from tests.conftest import make_account
from tests.test_pages import csrf_from, sign_in


@pytest.fixture(autouse=True)
def fresh_client():
    import tests.test_pages as pages_module
    pages_module.client = TestClient(app)
    global client
    client = pages_module.client
    yield


def post(path, data, page_path=None):
    token = csrf_from(client.get(page_path or path).text)
    return client.post(path, data={"csrf_token": token, **data}, follow_redirects=False)


def test_an_admin_with_no_policy_can_only_look(db, world):
    looker = make_account(db, "looker@invis.in", "admin", policy=None)
    assert perms.effective_permissions(db, looker.id) == perms.VIEW_ONLY
    sign_in("looker@invis.in")
    for path in ("/classes", "/orders", "/customers", f"/customers/{world['customer'].id}", "/reviews", "/insights/sales"):
        assert client.get(path).status_code == 200, path
    cls = world["class"]
    edit = post(f"/classes/{cls.id}/details", {"title": "Changed"}, f"/classes/{cls.id}")
    assert edit.status_code == 403
    assert client.get("/admins").status_code == 403
    assert "Record a sale" not in client.get("/orders").text


def test_the_admins_page_flags_an_admin_with_no_policy(db, world):
    make_account(db, "looker@invis.in", "admin", policy=None)
    sign_in("sudheesh@invis.in")
    page = client.get("/admins").text
    assert "No policy: can only look" in page and "can only look" in page


@pytest.mark.parametrize("path,data,page_path", [
    ("/customers/{customer}/email", {"email": "new@example.org", "reason": "Asked by phone"}, "/customers/{customer}"),
    ("/customers/{customer}/status", {"action": "verify", "reason": "Checked"}, "/customers/{customer}"),
    ("/orders/{order}/paid", {"reference": "UTR123"}, "/orders/{order}"),
    ("/access/give", {"email": "{email}", "item_id": "{album}", "reason": "Scholarship"}, "/access"),
    ("/orders/new", {"email": "{email}", "item_id": "{album}", "price_kind": "fresh", "currency": "INR",
                     "free": "1", "reference": ""}, "/orders/new"),
])
def test_without_the_sensitive_permission_these_are_refused(db, world, path, data, page_path):
    ids = {"customer": world["customer"].id, "order": world["order"].id, "album": world["album"].id,
           "email": world["customer"].email}
    sign_in("anitha@invis.in")  # the staff policy: every permission that is not sensitive
    response = post(path.format(**ids), {k: v.format(**ids) for k, v in data.items()}, page_path.format(**ids))
    assert response.status_code == 403


def test_the_buttons_for_them_are_hidden_without_the_permission(db, world):
    pending = make_account(db, "pending@example.org", "customer", status="pending")

    def shown(email):
        sign_in(email)
        customer = client.get(f"/customers/{pending.id}").text
        return {"Change email" in customer, "Mark the email as verified" in customer,
                "Given free" in client.get("/orders/new").text, "Give access" in client.get("/access").text}
    assert shown("sudheesh@invis.in") == {True}
    client.cookies.clear()
    assert shown("anitha@invis.in") == {False}


@pytest.mark.parametrize("path,data,page_path", [
    ("/customers/{customer}/email", {"email": "new@example.org", "reason": "Asked by phone"}, "/customers/{customer}"),
    ("/customers/{customer}/status", {"action": "verify", "reason": "Checked"}, "/customers/{customer}"),
    ("/orders/{order}/paid", {"reference": "UTR123"}, "/orders/{order}"),
    ("/access/give", {"email": "{email}", "item_id": "{album}", "reason": "Scholarship"}, "/access"),
    ("/orders/new", {"email": "{email}", "item_id": "{album}", "price_kind": "fresh", "currency": "INR",
                     "free": "1", "reference": ""}, "/orders/new"),
])
def test_with_the_permission_they_ask_to_confirm_after_ten_minutes(db, world, monkeypatch, path, data, page_path):
    ids = {"customer": world["customer"].id, "order": world["order"].id, "album": world["album"].id,
           "email": world["customer"].email}
    sign_in("sudheesh@invis.in")
    token = csrf_from(client.get(page_path.format(**ids)).text)
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 11 * 60)
    response = client.post(path.format(**ids), data={"csrf_token": token, **{k: v.format(**ids) for k, v in data.items()}},
                           follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"].startswith("/confirm?next=")


def test_a_paid_offline_sale_and_other_account_changes_stay_with_the_staff_policy(db, world):
    ids = {"email": world["customer"].email, "album": world["album"].id}
    sign_in("anitha@invis.in")
    sale = post("/orders/new", {"email": ids["email"], "item_id": str(ids["album"]), "price_kind": "fresh",
                                "currency": "INR", "reference": "UTR-77", "amount": "500"}, "/orders/new")
    assert sale.status_code == 303 and re.fullmatch(r"/orders/\d+", sale.headers["location"])
    suspend = post(f"/customers/{world['customer'].id}/status", {"action": "suspend", "reason": "Chargeback"},
                   f"/customers/{world['customer'].id}")
    assert suspend.status_code == 303 and "/confirm" not in suspend.headers["location"]
    db.expire_all()
    assert db.get(Account, world["customer"].id).status == "suspended"
