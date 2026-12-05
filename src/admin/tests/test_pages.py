"""Every page opens, with real-looking data behind it, for a superadmin and for a plain admin."""

import re

import pytest
from fastapi.testclient import TestClient

from app import mailer
from app.main import app


@pytest.fixture(autouse=True)
def fresh_client():
    global client
    client = TestClient(app)
    yield


def csrf_from(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def sign_in(email: str) -> None:
    client.post("/login", data={"email": email, "csrf_token": csrf_from(client.get("/login").text)})
    pin = [p for to, p in mailer._outbox if to == email][-1]
    client.post("/login/code", data={"pin": pin, "csrf_token": csrf_from(client.get("/login/code").text)})


def pages(w) -> list[str]:
    cls, album = w["class"].id, w["album"].id
    paths = ["/", "/search?q=ka", "/classes", "/classes?attention=1", "/classes/new", "/music", "/music/new",
             f"/music/{album}", "/galleries", "/galleries/new", f"/galleries/{w['gallery'].id}", "/collections",
             "/collections/new?kind=project", f"/collections/{w['project'].id}", "/products", "/products/new",
             f"/products/{w['product'].id}", "/articles", "/articles/new", "/media", "/media/new",
             f"/media/{w['video'].id}", "/people", "/people/new", f"/people/{w['guru']}", "/customers",
             f"/customers/{w['customer'].id}", "/orders", "/orders/new", f"/orders/{w['order'].id}", "/access",
             "/coupons", "/coupons/new", "/shipments", "/shipments/waiting", "/carts", "/revenue", "/revenue/rules",
             f"/revenue/rules/{w['rule'].id}", "/payouts", f"/payouts/new?person={w['guru']}",
             f"/payouts/{w['payout'].id}", "/reviews", "/feedback", "/certificates", "/insights/sales",
             "/insights/sales?period=custom&date_from=2020-01-01&date_to=2030-01-01", "/insights/catalogue",
             "/insights/visitors", "/site", f"/site/blocks/{w['block'].id}", "/settings/lists", "/activity",
             "/activity?view=content", "/activity?view=signins", "/admins", f"/admins/{w['admin'].id}"]
    for tab in ("details", "videos", "pricing", "images", "people", "categories", "more", "sales", "reviews", "history"):
        paths.append(f"/classes/{cls}?tab={tab}")
    for tab in ("details", "members", "images", "people", "categories", "pricing", "sales", "more", "history"):
        paths.append(f"/music/{album}?tab={tab}")
    for tab in ("details", "images", "pricing", "people", "categories", "more", "sales", "reviews", "history"):
        paths.append(f"/products/{w['product'].id}?tab={tab}")
    for tab in ("profile", "biography", "forms", "work", "bank", "login"):
        paths.append(f"/people/{w['guru']}?tab={tab}")
    for tab in ("profile", "orders", "access", "activity", "signins"):
        paths.append(f"/customers/{w['customer'].id}?tab={tab}")
    from app.settings_svc import ref_lists
    paths += [f"/settings/lists/{name}" for name in ref_lists()]
    return paths


def test_every_page_opens_for_a_superadmin(db, world):
    sign_in("sudheesh@invis.in")
    for path in pages(world):
        response = client.get(path)
        assert response.status_code == 200, f"{path}: {response.status_code} {response.text[:300]}"
        assert "{{" not in response.text and "{%" not in response.text, path
        assert ">None<" not in response.text and "Undefined" not in response.text, path
        # A dict key that shares a method's name (now.items) prints the method instead of the value.
        assert "built-in method" not in response.text and "bound method" not in response.text, path
        # Markup built as a string gets escaped and shows up as text on the page.
        assert not re.search(r"&lt;(input|button|form|select|label|span|div)\b", response.text), path


def test_sales_export_is_a_csv(db, world):
    sign_in("sudheesh@invis.in")
    response = client.get("/insights/sales.csv?period=this_year")
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/csv")
    assert world["order"].order_number in response.text


def test_an_admin_sees_work_pages_but_not_sensitive_settings(db, world):
    sign_in("anitha@invis.in")
    for path in ("/classes", "/music", "/orders", "/revenue", "/reviews", "/insights/sales"):
        assert client.get(path).status_code == 200, path
    assert client.get("/admins").status_code == 403
    home = client.get("/").text
    assert "Admins and policies" not in home and "Orders" in home


def test_home_lists_what_is_waiting(db, world):
    sign_in("sudheesh@invis.in")
    home = client.get("/").text
    assert "reviews waiting for a decision" in home
    assert "feedback messages to answer" in home
    assert "payouts to approve" in home
    assert "parcels to send" in home


def test_unknown_item_is_a_friendly_404(db, world):
    sign_in("sudheesh@invis.in")
    response = client.get("/music/999999")
    assert response.status_code == 404 and "could not be found" in response.text


def test_stylesheet_url_changes_with_its_content():
    """Browsers keep static files for a week, so the link must change when the file does."""
    html = client.get("/login").text
    match = re.search(r'href="(/static/admin\.css\?v=[0-9a-f]{10})"', html)
    assert match and client.get(match.group(1)).status_code == 200


def test_a_trailer_or_video_attached_to_an_item_is_a_video(db, world):
    from app import items
    from app.models import ItemMedia, Media
    items.add_image(db, world["product"], world["boss"], "trailer", url="https://www.youtube.com/embed/abc")
    items.add_image(db, world["product"], world["boss"], "cover", url="https://files.example/cover.jpg")
    kinds = {link.role: db.get(Media, link.media_id).media_type
             for link in db.query(ItemMedia).filter(ItemMedia.item_id == world["product"].id)}
    assert kinds == {"trailer": "video", "cover": "photo"}
