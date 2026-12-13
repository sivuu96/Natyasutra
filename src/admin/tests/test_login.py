import re
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import mailer
from app.main import app
from app.models import LoginAttempt, LoginPin
from tests.conftest import make_account

client = None


@pytest.fixture(autouse=True)
def fresh_client():
    """A new client (and cookie jar) for every test, so one test's sign-in can't leak into another."""
    global client
    client = TestClient(app)
    yield


def csrf_from(page_html: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', page_html)
    assert match, "page has no csrf token"
    return match.group(1)


def get_csrf(path: str = "/login") -> str:
    return csrf_from(client.get(path).text)


def sent_pin(email: str) -> str:
    matches = [pin for to, pin in mailer._outbox if to == email]
    assert matches, "no PIN was emailed"
    return matches[-1]


def test_admin_signs_in_with_emailed_pin(db):
    make_account(db, "admin@example.org", "superadmin")
    token = get_csrf()
    response = client.post("/login", data={"email": "admin@example.org", "csrf_token": token},
                           follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login/code"

    pin = sent_pin("admin@example.org")
    assert len(pin) == 6 and pin.isdigit()

    token = get_csrf("/login/code")
    response = client.post("/login/code", data={"pin": pin, "csrf_token": token},
                           follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/"
    assert client.get("/").status_code == 200


def test_pin_is_stored_only_as_a_hash(db):
    account = make_account(db, "admin@example.org", "admin")
    client.post("/login", data={"email": "admin@example.org", "csrf_token": get_csrf()})
    pin = sent_pin("admin@example.org")
    stored = db.execute(select(LoginPin).where(LoginPin.account_id == account.id)).scalar_one()
    assert pin not in stored.pin_hash and len(stored.pin_hash) == 64


def test_unknown_email_gets_the_same_reply_and_no_pin(db):
    response = client.post("/login", data={"email": "nobody@example.org", "csrf_token": get_csrf()},
                           follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login/code"
    assert mailer._outbox == []
    assert db.execute(select(LoginAttempt).where(LoginAttempt.outcome == "unknown_account")).first()


def test_customer_cannot_get_an_admin_pin(db):
    make_account(db, "customer@example.org", "customer")
    client.post("/login", data={"email": "customer@example.org", "csrf_token": get_csrf()})
    assert mailer._outbox == []


def test_wrong_pin_is_counted_and_locks_after_five_tries(db):
    make_account(db, "admin@example.org", "admin")
    client.post("/login", data={"email": "admin@example.org", "csrf_token": get_csrf()})
    real = sent_pin("admin@example.org")
    wrong = "000000" if real != "000000" else "111111"
    for _ in range(5):
        client.post("/login/code", data={"pin": wrong, "csrf_token": get_csrf("/login/code")})
    # Even the right code no longer works after five wrong tries.
    client.post("/login/code", data={"pin": real, "csrf_token": get_csrf("/login/code")})
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"


def test_expired_pin_is_refused(db):
    account = make_account(db, "admin@example.org", "admin")
    client.post("/login", data={"email": "admin@example.org", "csrf_token": get_csrf()})
    pin = sent_pin("admin@example.org")
    row = db.execute(select(LoginPin).where(LoginPin.account_id == account.id)).scalar_one()
    row.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.commit()
    client.post("/login/code", data={"pin": pin, "csrf_token": get_csrf("/login/code")})
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"


def test_forms_without_csrf_token_are_refused(db):
    make_account(db, "admin@example.org", "admin")
    response = client.post("/login", data={"email": "admin@example.org"})
    assert response.status_code == 400


def _code_page_after_a_wrong_code(db, email="admin@example.org"):
    """Ask for a code, type a wrong one: the code page as the browser holds it, with its cookie."""
    make_account(db, email, "admin")
    client.post("/login", data={"email": email, "csrf_token": get_csrf()})
    pin = sent_pin(email)
    client.post("/login/code", data={"pin": "000000" if pin != "000000" else "111111",
                                     "csrf_token": get_csrf("/login/code")})
    return pin, get_csrf("/login/code"), client.cookies.get("natya_admin")


def _send(cookie, token, pin):
    """One click's request, carrying the cookie the page had when it was clicked."""
    other = TestClient(app)
    other.cookies.set("natya_admin", cookie)
    return other.post("/login/code", data={"pin": pin, "csrf_token": token}, follow_redirects=False)


def test_the_right_code_sent_twice_by_one_browser_still_signs_in(db):
    """Review, 2026-12-13: a wrong code, then the right one sent twice (a double click while the page was
    slow). The second answer said 'not right' and its cookie replaced the signed-in one."""
    pin, token, cookie = _code_page_after_a_wrong_code(db)
    first, second = _send(cookie, token, pin), _send(cookie, token, pin)
    assert first.headers["location"] == "/" and second.headers["location"] == "/"
    after = TestClient(app)
    after.cookies.set("natya_admin", second.cookies.get("natya_admin"))
    assert after.get("/", follow_redirects=False).status_code == 200
    outcomes = [a.outcome for a in db.execute(select(LoginAttempt).order_by(LoginAttempt.id)).scalars()]
    assert outcomes[-3:] == ["pin_wrong", "pin_ok", "pin_ok_again"]


def test_a_used_code_does_not_sign_in_another_browser_or_later_or_when_wrong(db):
    pin, token, cookie = _code_page_after_a_wrong_code(db)
    assert _send(cookie, token, pin).headers["location"] == "/"
    # another browser (another key, or none) with the same code
    from app import auth
    assert auth.verify_pin(db, "admin@example.org", pin, None, None, browser_key="someone-else") is None
    assert auth.verify_pin(db, "admin@example.org", pin, None, None) is None
    # the same browser with a wrong code
    wrong = "123456" if pin != "123456" else "654321"
    assert _send(cookie, token, wrong).headers["location"] == "/login/code"
    # the same browser, the right code, more than a minute later
    record = db.execute(select(LoginPin).order_by(LoginPin.id.desc())).scalars().first()
    record.signed_in_at = record.signed_in_at - timedelta(seconds=61)
    db.commit()
    assert _send(cookie, token, pin).headers["location"] == "/login/code"
