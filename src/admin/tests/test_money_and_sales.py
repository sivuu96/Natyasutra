"""The rules behind sales, access, coupons, revenue and payouts."""

import re
import time
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import mailer, perms, revenue, sales
from app.content import ValidationError
from app.main import app
from app.models import AdminAction, Entitlement, Order, Payment, PayoutLine, RevenueEntry
from tests.test_pages import csrf_from, sign_in


@pytest.fixture(autouse=True)
def fresh_client():
    import tests.test_pages as pages_module
    pages_module.client = TestClient(app)
    global client
    client = pages_module.client
    yield


# ---------- revenue split ----------

def test_split_takes_off_the_top_then_shares_then_tds(db, world):
    entry = db.execute(select(RevenueEntry)).scalars().first()
    lines = {head.code: rl.amount for rl, head, _ in revenue.entries_for_lines(db, [entry.order_item_id])[0][1]}
    assert entry.gross_amount == Decimal("1500.00")
    assert lines["gst"] == Decimal("270.00")       # 18% of 1500
    assert lines["guru"] == Decimal("738.00")      # 60% of the 1230 left
    assert lines["admin"] == Decimal("492.00")     # 40% of the 1230 left
    assert lines["tds"] == Decimal("73.80")        # 10% of the guru's 738


def test_rule_problems_are_explained(db, world):
    lines = revenue.rule_lines(db, world["rule"].id)
    assert revenue.check_rule(lines) == []
    problems = revenue.check_rule([l for l in lines if l[1].code != "admin"])
    assert any("60" in p and "not given to anyone" in p for p in problems)


def test_balance_is_net_of_tds_and_waits_in_the_payout(db, world):
    balance = next(b for b in revenue.balances(db) if b["contributor_id"] == world["guru"])
    assert balance["earned"] == Decimal("664.20")
    assert balance["waiting"] == Decimal("664.20") and balance["owed"] == 0


def test_two_shares_for_one_person_in_one_sale_are_both_owed(db, world):
    """A guru who is also the co-teacher gets two shares of the same sale. Both must be payable."""
    from app.models import DeductionHead, RevenueLine
    co = DeductionHead(code="co", title="CO", stage="share", is_payee_line=True, sort_order=9)
    db.add(co)
    db.flush()
    entry = db.execute(select(RevenueEntry)).scalars().first()
    db.add(RevenueLine(entry_id=entry.id, head_id=co.id, contributor_id=world["guru"], amount=Decimal("100.00")))
    db.commit()
    revenue.cancel(db, world["boss"], world["payout"], "Redo")
    shares = revenue.unpaid_shares(db, world["guru"], "INR")
    assert len(shares) == 2 and sum(s["net"] for s in shares) == Decimal("764.20")
    balance = next(b for b in revenue.balances(db) if b["contributor_id"] == world["guru"])
    assert balance["earned"] == balance["owed"] == Decimal("764.20")


# ---------- payouts ----------

def test_requester_cannot_approve_and_paying_needs_approval(db, world):
    payout = world["payout"]
    with pytest.raises(ValidationError):
        revenue.approve(db, world["admin"], payout)
    with pytest.raises(ValidationError):
        revenue.mark_paid(db, world["boss"], payout, None, "REF")
    revenue.approve(db, world["boss"], payout)
    revenue.mark_paid(db, world["boss"], payout, date.today(), "NEFT-1")
    assert payout.status == "paid"
    balance = next(b for b in revenue.balances(db) if b["contributor_id"] == world["guru"])
    assert balance["paid"] == Decimal("664.20")


def test_cancelling_a_payout_frees_its_sales(db, world):
    revenue.cancel(db, world["boss"], world["payout"], "Wrong account")
    assert db.execute(select(PayoutLine).where(PayoutLine.payout_id == world["payout"].id)).first() is None
    assert len(revenue.unpaid_shares(db, world["guru"], "INR")) == 1


# ---------- orders ----------

def test_offline_sale_pays_gives_access_and_logs(db, world):
    order = world["order"]
    assert order.status == "paid" and order.order_number.startswith("NS-")
    payment = db.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    assert payment.gateway == "offline" and payment.gateway_payment_id == "UTR123"
    access = db.execute(select(Entitlement).where(Entitlement.account_id == world["customer"].id,
                                                  Entitlement.item_id == world["class"].id)).scalar_one()
    assert access.access_end is not None and access.access_end > access.access_start + timedelta(days=364)
    assert db.execute(select(AdminAction).where(AdminAction.action == "order.offline_sale")).first()


def test_early_renewal_extends_from_the_current_end(db, world):
    first = db.execute(select(Entitlement).where(Entitlement.item_id == world["class"].id)).scalar_one()
    sales.record_offline_sale(db, world["admin"], {"email": world["customer"].email, "item_id": world["class"].id,
                                                   "price_kind": "fresh", "currency": "INR", "amount": None,
                                                   "reference": "UTR124", "free": False})
    second = db.execute(select(Entitlement).where(Entitlement.item_id == world["class"].id)
                        .order_by(Entitlement.id.desc())).scalars().first()
    assert second.access_end.date() >= (first.access_end + timedelta(days=364)).date()


def test_partial_then_full_refund(db, world):
    order = world["order"]
    sales.refund(db, order, world["boss"], Decimal("500"), take_access=False, reason="Paid twice")
    assert order.status == "paid" and order.refunded_inr == Decimal("500")
    with pytest.raises(ValidationError):
        sales.refund(db, order, world["boss"], Decimal("1001"), take_access=False, reason="Too much")
    sales.refund(db, order, world["boss"], None, take_access=True, reason="Could not attend")
    assert order.status == "refunded"
    entry = db.execute(select(RevenueEntry).where(RevenueEntry.order_item_id.in_(
        [l.id for l, _ in sales.order_lines(db, order.id)]))).scalar_one()
    assert entry.status != "calculated"
    assert all(e.status == "revoked" for e in db.execute(select(Entitlement).where(
        Entitlement.item_id == world["class"].id)).scalars())


def test_only_unpaid_orders_can_be_cancelled(db, world):
    with pytest.raises(ValidationError):
        sales.cancel(db, world["order"], world["admin"])


def test_access_needs_a_reason_and_can_be_extended_and_taken(db, world):
    with pytest.raises(ValidationError):
        sales.give_access(db, world["admin"], world["customer"].email, world["album"].id, None, " ")
    given = sales.give_access(db, world["admin"], world["customer"].email, world["album"].id, None, "Scholarship")
    assert given.access_end is None and sales.access_state(given) == "active"
    sales.take_access(db, world["admin"], given, "Ended early")
    assert sales.access_state(given) == "revoked"
    sales.extend_access(db, world["admin"], given, date.today() + timedelta(days=30), "Restored")
    assert sales.access_state(given) == "active"


# ---------- through the pages ----------

def test_a_superadmin_records_a_sale_through_the_page(db, world):
    sign_in("sudheesh@invis.in")
    token = csrf_from(client.get("/orders/new").text)
    response = client.post("/orders/new", data={"csrf_token": token, "email": world["customer"].email,
                                                "item_id": str(world["album"].id), "price_kind": "fresh",
                                                "currency": "INR", "reference": "UTR999"}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"].startswith("/orders/")
    assert "₹300" in client.get(response.headers["location"]).text


def test_a_sale_without_a_reference_is_refused(db, world):
    sign_in("sudheesh@invis.in")
    token = csrf_from(client.get("/orders/new").text)
    client.post("/orders/new", data={"csrf_token": token, "email": world["customer"].email,
                                     "item_id": str(world["album"].id), "currency": "INR"})
    assert db.execute(select(Order).where(Order.status == "paid")).scalars().all().__len__() == 2


def test_discount_codes_are_unique_and_upper_case(db, world):
    sign_in("sudheesh@invis.in")
    token = csrf_from(client.get("/discounts/new").text)
    base = {"csrf_token": token, "name": "Summer offer", "effect_type": "percent_off", "value_percent": "10",
            "status": "active", "stacking": "alone", "item_scope": "listed_items", "applies_to_price_kind": "fresh",
            "priority": "100", "max_per_order": "1"}
    client.post("/discounts/new", data={**base, "code": "summer 10"})
    from app.models import DiscountCode
    assert db.execute(select(DiscountCode.code).where(DiscountCode.code == "SUMMER10")).first()
    page = client.post("/discounts/new", data={**base, "name": "Another", "code": "diwali25"},
                       follow_redirects=True).text
    assert "already uses that code" in page


# ---------- permissions and confirmation ----------

def test_admin_without_price_permission_is_refused(db, world):
    sign_in("anitha@invis.in")
    token = csrf_from(client.get(f"/music/{world['album'].id}?tab=pricing").text)
    response = client.post(f"/items/{world['album'].id}/pricing", data={"csrf_token": token, "access": "free"},
                           follow_redirects=False)
    assert response.status_code == 403


def test_sensitive_change_after_ten_minutes_asks_to_confirm(db, world, monkeypatch):
    sign_in("sudheesh@invis.in")
    token = csrf_from(client.get(f"/payouts/{world['payout'].id}").text)
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 11 * 60)
    response = client.post(f"/payouts/{world['payout'].id}/approve", data={"csrf_token": token},
                           headers={"referer": f"http://testserver/payouts/{world['payout'].id}"},
                           follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"].startswith("/confirm?next=")
    # confirm with an emailed code
    page = client.get(response.headers["location"]).text
    client.post("/confirm/send", data={"csrf_token": csrf_from(page), "next": f"/payouts/{world['payout'].id}"})
    pin = [p for to, p in mailer._outbox if to == "sudheesh@invis.in"][-1]
    page = client.get(f"/confirm?next=/payouts/{world['payout'].id}").text
    done = client.post("/confirm", data={"csrf_token": csrf_from(page), "pin": pin,
                                         "next": f"/payouts/{world['payout'].id}"}, follow_redirects=False)
    assert done.headers["location"] == f"/payouts/{world['payout'].id}"
    again = client.post(f"/payouts/{world['payout'].id}/approve", data={"csrf_token": token}, follow_redirects=False)
    assert again.status_code == 303 and again.headers["location"] == f"/payouts/{world['payout'].id}"
    db.expire_all()
    assert db.get(type(world["payout"]), world["payout"].id).status == "approved"


def test_confirm_never_redirects_off_site(db, world, monkeypatch):
    sign_in("sudheesh@invis.in")
    response = client.get("/confirm?next=https://evil.example/", follow_redirects=False)
    assert response.headers["location"] == "/"  # just signed in: already confirmed, so it goes on
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 11 * 60)
    page = client.get("/confirm?next=https://evil.example/").text
    assert 'value="/"' in page and "evil.example" not in page


def test_a_policy_narrows_an_admin(db, world):
    from tests.conftest import give_policy, make_account
    narrow = make_account(db, "narrow@invis.in", "admin", policy=None)
    give_policy(db, narrow, "moderator_only", ["feedback.view"])
    db.commit()
    assert perms.effective_permissions(db, narrow.id) == {"feedback.view"}
    sign_in("narrow@invis.in")
    assert client.get("/reviews").status_code == 200
    assert client.get("/orders").status_code == 403


def test_permission_codes_match_the_seeded_list():
    from pathlib import Path
    ddl = Path(__file__).resolve().parents[2] / "db" / "ddl"
    seeded, sensitive = set(), {}
    for path in sorted(ddl.glob("*.sql")):  # in order, so a later file's change wins
        text = path.read_text(encoding="utf-8")
        for code, flag in re.findall(r"\((?:\d+,\s*)?'([a-z_]+\.[a-z_]+)',\s*'[a-z_]+',\s*'[a-z_]+',\s*([01])", text):
            seeded.add(code)
            sensitive[code] = flag == "1"
        for flag, code in re.findall(r"SET is_sensitive = ([01]) WHERE code = '([a-z_.]+)'", text):
            sensitive[code] = flag == "1"
        for code in re.findall(r"DELETE FROM usr_permissions WHERE code = '([a-z_.]+)'", text):
            seeded.discard(code)
    missing = set(perms.PERMISSIONS) - seeded
    assert not missing, f"Seed these in a new db/ddl file: {sorted(missing)}"
    extra = seeded - set(perms.PERMISSIONS)
    assert not extra, f"Remove these in a new db/ddl file, or add them to perms.py: {sorted(extra)}"
    wrong = {code for code, (_, flag) in perms.PERMISSIONS.items() if sensitive.get(code) != flag}
    assert not wrong, f"The database's is_sensitive differs from perms.py for: {sorted(wrong)}"


# ---------- bank details ----------

def test_bank_numbers_are_encrypted_and_revealing_is_logged(db, world):
    from app import people
    from app.models import Contributor
    person = db.get(Contributor, world["guru"])
    bank = people.add_bank(db, world["boss"], person, {"holder_name": "Guru Test", "ifsc": "sbin0001234",
                                                       "account_number": "1234 5678 9012", "account_number_again": "123456789012"})
    assert bank.account_last4 == "9012" and b"123456789012" not in bank.account_number_enc
    assert bank.ifsc == "SBIN0001234"
    assert people.reveal_bank(db, world["boss"], person, bank.id) == "123456789012"
    assert db.execute(select(AdminAction).where(AdminAction.action == "bank.reveal")).first()
    with pytest.raises(ValidationError):
        people.add_bank(db, world["boss"], person, {"holder_name": "X", "account_number": "123456",
                                                    "account_number_again": "123457"})


def test_a_bad_bank_key_is_reported_not_crashed(db, world, monkeypatch):
    from app import security
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "bank_data_key", "CHANGE_ME")
    assert security.bank_key_available() is False
