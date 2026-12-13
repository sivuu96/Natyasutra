"""Every page opens, with real-looking data behind it, for a superadmin and for a plain admin."""

import html
import re
from urllib.parse import urlsplit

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
             f"/music/{album}", "/photo-gallery", "/video-gallery", f"/photo-gallery/{w['gallery'].id}",
             f"/photo-gallery/{w['gallery'].id}?tab=members", "/music/categories", "/collections",
             "/collections/new?kind=project", f"/collections/{w['project'].id}", "/products", "/products/new",
             f"/products/{w['product'].id}", "/articles", "/articles/updates", "/articles/updates/new", "/articles/media",
             "/articles/media/new", "/pages", "/pages/new",
             f"/pages/new?collection={w['project'].id}", "/media",
             f"/media/{w['video'].id}", "/people", "/people/new", f"/people/{w['guru']}", "/customers",
             f"/customers/{w['customer'].id}", "/orders", "/orders/new", f"/orders/{w['order'].id}", "/access",
             "/discounts", "/discounts/new", "/shipments", "/shipments/waiting", "/carts", "/revenue", "/revenue/rules",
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


# What a reader must never see. Checked on the text the browser shows, without tags or form fields.
DISPLAY_BUGS = {
    # A template tag that wasn't run.
    "template syntax": re.compile(r"\{\{|\{%"),
    # A dict key that shares a method's name (now.items) prints the method; other Python reprs.
    "python object": re.compile(r"built-in method|bound method|<function |object at 0x|Decimal\(|datetime\.(date|datetime)\("),
    # A missing value joined into text with ~ (a plain None prints nothing). "None ticked" is real text.
    "missing value": re.compile(r"\bNone\b(?! ticked| on file)|\bUndefined\b|\bnan\b"),
    # Markup built as a string is escaped, and shows as text.
    "escaped markup": re.compile(r"<\s*/?\s*(input|button|form|select|label|span|div|p|br|a|strong|em|li|iframe)\b[^>]*>", re.I),
    # Text escaped twice shows its entities.
    "entity": re.compile(r"&(amp|lt|gt|quot|nbsp|#\d+|#x[0-9a-f]+);", re.I),
    # UTF-8 read as Latin-1.
    "mojibake": re.compile(r"Ã.|â€|�"),
}


def display_bugs(page: str) -> list[str]:
    text = re.sub(r"<(script|style|textarea|select)\b.*?</\1>", " ", page, flags=re.S | re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    found = []
    for name, rx in DISPLAY_BUGS.items():
        for m in rx.finditer(text):
            found.append(f"{name}: ...{' '.join(text[max(0, m.start() - 50):m.end() + 50].split())}...")
    return found


def test_display_checks_catch_the_bugs_they_are_for():
    assert display_bugs("<p>&lt;built-in method items of dict object at 0x7e&gt;</p>")
    assert display_bugs('<p>&lt;input type="hidden" name="status"&gt;</p>')
    assert display_bugs("<p>Paid 20 Jun 2023, reference None</p>")
    assert display_bugs("<p>Tom &amp;amp; Jerry</p>") and display_bugs("<p>CafÃ©</p>")
    assert not display_bugs('<p>None ticked means any state.</p><textarea>&lt;p&gt;</textarea><input value="None">')


def test_every_page_opens_for_a_superadmin(db, world):
    sign_in("sudheesh@invis.in")
    for path in pages(world):
        response = client.get(path)
        assert response.status_code == 200, f"{path}: {response.status_code} {response.text[:300]}"
        assert not display_bugs(response.text), (path, display_bugs(response.text))


def test_every_linked_page_reads_cleanly(db, world):
    """Follows the links on every page, as a person would, up to 5 pages per kind of address."""
    sign_in("sudheesh@invis.in")
    queue, seen, per_kind = list(pages(world)), set(), {}
    while queue:
        path = queue.pop(0)
        parts = urlsplit(path)
        kind = re.sub(r"\d+", "N", parts.path) + "?" + re.sub(r"=[^&]*", "", parts.query)
        if path in seen or per_kind.get(kind, 0) >= 5:
            continue
        seen.add(path)
        per_kind[kind] = per_kind.get(kind, 0) + 1
        response = client.get(path)
        assert response.status_code == 200, f"{path}: {response.status_code}"
        if "text/html" not in response.headers.get("content-type", ""):
            continue
        assert not display_bugs(response.text), (path, display_bugs(response.text))
        for href in re.findall(r'href="(/[^"#]*)"', response.text):
            href = html.unescape(href)
            if not re.match(r"/(logout|static)|.*\.csv", href):
                queue.append(href)
    assert len(seen) > 100, len(seen)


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
    assert "payouts to approve" not in home  # payments are recorded, not approved (2026-12-13)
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
