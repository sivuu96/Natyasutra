"""The review of 2026-12-09: orders by how they were paid, refunds with their own date and reason, one
machine at a time for customers, and pictures uploaded from the computer to file storage."""

import io
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app import customer_sessions, galleries, items, reports, sales, uploads
from app.config import get_settings
from app.content import ValidationError
from app.main import app
from app.models import CustomerSession, Item, Media, Order, Payment, Refund
from tests.test_pages import csrf_from, sign_in


@pytest.fixture(autouse=True)
def fresh_client():
    import tests.test_pages as pages_module
    pages_module.client = TestClient(app)
    global client
    client = pages_module.client
    yield


# ---------- orders: paid through ----------

def _paid_by_paypal(db, world):
    order = sales.record_offline_sale(db, world["admin"], {"email": world["customer"].email, "item_id": world["class"].id,
                                                           "price_kind": "fresh", "currency": "USD", "amount": None,
                                                           "reference": "PP1", "free": False})
    payment = db.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one()
    payment.gateway = "paypal"
    db.commit()
    return order


def test_orders_can_be_shown_by_how_they_were_paid(db, world):
    paypal = _paid_by_paypal(db, world)
    ids = lambda gateway: {o.id for o, _ in db.execute(sales.orders_query(gateway=gateway)).all()}
    assert paypal.id in ids("paypal") and world["order"].id not in ids("paypal")
    assert world["order"].id in ids("offline") and paypal.id not in ids("offline")
    assert ids("") >= {paypal.id, world["order"].id}
    sign_in("sudheesh@invis.in")
    page = client.get("/orders?gateway=paypal").text
    assert "Paid through" in page and paypal.order_number in page and world["order"].order_number not in page
    assert "PayPal" in client.get(f"/orders/{paypal.id}").text


# ---------- refunds: dated, with a reason ----------

def test_a_refund_needs_a_reason_and_keeps_its_own_date(db, world):
    order = world["order"]
    with pytest.raises(ValidationError, match="why"):
        sales.refund(db, order, world["boss"], Decimal("100"), take_access=False, reason=" ")
    order.created_at = datetime.utcnow() - timedelta(days=70)  # an older order, refunded today
    db.commit()
    sales.refund(db, order, world["boss"], Decimal("100"), take_access=False, reason="Paid twice",
                 reference="rfnd_123")
    refund = db.execute(select(Refund).where(Refund.order_id == order.id)).scalar_one()
    assert (refund.amount, refund.currency, refund.reference) == (Decimal("100"), "INR", "rfnd_123")
    assert datetime.utcnow() - refund.created_at < timedelta(minutes=1)
    month = reports.month_sales(db)
    assert month["refunds"]["count"] == 1 and month["refunds"]["inr"] == Decimal("100")
    assert month["now"]["refund_inr"] == Decimal("100")  # this month's refund, though the order is older
    sign_in("sudheesh@invis.in")
    home = client.get("/").text
    assert "Refunds" in home and "Latest refunds" in home and "Paid twice" in home and order.order_number in home
    page = client.get(f"/orders/{order.id}").text
    assert "Paid twice" in page and "rfnd_123" in page and 'name="reason"' in page


def test_the_refund_form_asks_why(db, world):
    sign_in("sudheesh@invis.in")
    order = world["order"]
    token = csrf_from(client.get(f"/orders/{order.id}").text)
    client.post(f"/orders/{order.id}/refund", data={"csrf_token": token, "amount": "50", "reason": ""})
    db.expire_all()
    assert db.get(Order, order.id).refunded_inr == 0
    client.post(f"/orders/{order.id}/refund", data={"csrf_token": token, "amount": "50", "reason": "Class cancelled"})
    db.expire_all()
    assert db.get(Order, order.id).refunded_inr == Decimal("50")


# ---------- one machine at a time ----------

def test_signing_in_on_another_machine_signs_the_first_out(db, world):
    customer = world["customer"]
    laptop = customer_sessions.start(db, customer.id, "Laptop browser", "10.0.0.1")
    assert customer_sessions.find(db, laptop) is not None
    phone = customer_sessions.start(db, customer.id, "Phone browser", "10.0.0.2")
    assert customer_sessions.find(db, laptop) is None and customer_sessions.find(db, phone) is not None
    ended = db.execute(select(CustomerSession).where(CustomerSession.user_agent == "Laptop browser")).scalar_one()
    assert ended.end_reason == "newer_sign_in"
    stored = db.execute(select(CustomerSession.token_hash)).scalars().all()
    assert phone not in stored and customer_sessions.hash_token(phone) in stored  # only the hash is kept


def test_the_rule_can_be_switched_off_in_settings(db, world):
    sign_in("sudheesh@invis.in")
    token = csrf_from(client.get("/settings/lists").text)
    client.post("/settings/one-device", data={"csrf_token": token})  # unticked
    db.expire_all()
    assert customer_sessions.one_device(db) is False
    customer = world["customer"]
    first = customer_sessions.start(db, customer.id, "Laptop")
    second = customer_sessions.start(db, customer.id, "Phone")
    assert customer_sessions.find(db, first) and customer_sessions.find(db, second)
    client.post("/settings/one-device", data={"csrf_token": token, "on": "1"})
    db.expire_all()
    assert customer_sessions.one_device(db) is True


def test_staff_see_where_a_customer_is_signed_in_and_can_sign_them_out(db, world):
    customer = world["customer"]
    token = customer_sessions.start(db, customer.id, "Mozilla/5.0 Phone")
    sign_in("sudheesh@invis.in")
    page = client.get(f"/customers/{customer.id}?tab=signins").text
    assert "Signed in on the site now" in page and "Mozilla/5.0 Phone" in page
    session = customer_sessions.find(db, token)
    client.post(f"/customers/{customer.id}/sessions/{session.id}/end", data={"csrf_token": csrf_from(page)})
    db.expire_all()
    assert customer_sessions.find(db, token) is None
    assert db.get(CustomerSession, session.id).end_reason == "staff"
    customer_sessions.sign_out(db, customer_sessions.start(db, customer.id, "Laptop"))
    assert db.execute(customer_sessions.active_query(customer.id)).first() is None


# ---------- uploading pictures ----------

@pytest.fixture
def folder(tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "media_bucket", "")
    monkeypatch.setattr(settings, "media_dir", str(tmp_path))
    return tmp_path


def _jpeg(width=2000, height=1000) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), (180, 90, 20)).save(out, "JPEG")
    return out.getvalue()


def _upload(data: bytes, content_type="image/jpeg", name="stage.jpg") -> str:
    token = csrf_from(client.get("/media/new").text)
    answer = client.post("/uploads/start", data={"csrf_token": token, "filename": name, "content_type": content_type,
                                                 "size": str(len(data))}, headers={"X-Natya-Fetch": "1"}).json()
    assert answer["ok"], answer
    sent = client.post(answer["url"], data=answer["fields"], files={"file": (name, data, content_type)})
    assert sent.status_code == 204, sent.text
    return answer["key"]


def test_a_picture_goes_to_storage_and_gets_its_web_sizes(db, world, folder):
    sign_in("sudheesh@invis.in")
    key = _upload(_jpeg())
    assert key.startswith("uploads/") and (folder / key).is_file()
    items.add_image(db, world["class"], world["boss"], "cover", url=key, alt_text="The stage")
    media = db.execute(select(Media).where(Media.storage_key == key)).scalar_one()
    assert (media.source, media.mime_type, media.width, media.height) == ("upload", "image/jpeg", 2000, 1000)
    for width in uploads.WIDTHS:
        with Image.open(folder / uploads.sized_key(key, width)) as small:
            assert small.format == "WEBP" and small.size[0] == min(width, 2000)
    page = client.get(f"/classes/{world['class'].id}?tab=images").text
    assert "data-upload" in page and f"/uploads/files/{uploads.sized_key(key, 320)}" in page
    assert client.get(f"/uploads/files/{key}").content == (folder / key).read_bytes()


def test_a_gallery_photo_and_a_library_photo_can_be_uploaded(db, world, folder):
    sign_in("sudheesh@invis.in")
    member = galleries.add(db, world["boss"], world["gallery"], _upload(_jpeg(600, 400)), "Opening", "")
    assert db.get(Media, member.id).source == "upload" and db.get(Media, member.id).width == 600
    key = _upload(_jpeg(300, 300))
    token = csrf_from(client.get("/media/new").text)
    answer = client.post("/media/upload", data={"csrf_token": token, "title": "Rehearsal", "upload": key,
                                                "alt_text": "Dancers rehearsing"}, follow_redirects=False)
    assert answer.status_code == 303
    photo = db.execute(select(Item).where(Item.title == "Rehearsal")).scalar_one()
    assert db.get(Media, photo.id).storage_key == key


def test_a_share_picture_can_be_an_upload(db, world, folder):
    sign_in("sudheesh@invis.in")
    from app.forms import Field, parse
    key = _upload(_jpeg(1200, 630))
    data = parse([Field("share_image_key", "Share picture", "picture", max=500)], {"share_image_key": key})
    assert data["share_image_key"] == key and (folder / uploads.sized_key(key, 800)).is_file()
    assert parse([Field("p", "Picture", "picture")], {"p": "legacy/guru/a.jpg"})["p"] == "legacy/guru/a.jpg"
    with pytest.raises(ValidationError, match="https://"):
        parse([Field("p", "Picture", "picture")], {"p": "ftp://x/a.jpg"})


def test_only_pictures_within_the_limits_are_taken(db, world, folder):
    sign_in("sudheesh@invis.in")
    token = csrf_from(client.get("/media/new").text)
    for content_type, size in (("application/pdf", "100"), ("image/jpeg", str(uploads.MAX_BYTES + 1))):
        answer = client.post("/uploads/start", data={"csrf_token": token, "filename": "x", "content_type": content_type,
                                                     "size": size}, headers={"X-Natya-Fetch": "1"})
        assert answer.status_code == 400
    key = _upload(b"not really a picture", name="fake.jpg")
    with pytest.raises(ValidationError, match="not a picture"):
        uploads.claim(key)
    with pytest.raises(ValidationError, match="not an uploaded picture"):
        uploads.claim("legacy/../../etc/passwd")
    answer = client.post("/uploads/start", data={"csrf_token": token, "filename": "a.jpg", "content_type": "image/jpeg",
                                                 "size": "10"}, headers={"X-Natya-Fetch": "1"}).json()
    forged = dict(answer["fields"], signature="0" * 64)
    assert client.post(answer["url"], data=forged, files={"file": ("a.jpg", b"0123456789", "image/jpeg")}).status_code == 400


def test_uploads_are_off_in_production_without_a_bucket(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "media_bucket", "")
    monkeypatch.setattr(settings, "app_env", "production")
    assert uploads.enabled() is False
    with pytest.raises(ValidationError, match="not set up"):
        uploads.start("a.jpg", "image/jpeg", 10)
