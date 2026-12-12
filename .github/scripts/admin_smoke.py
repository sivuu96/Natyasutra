"""End-to-end check of a running admin app, used by CI against real MySQL.

Signs in with an emailed PIN (read from the app's log: with SMTP_HOST empty and
APP_ENV=development the app logs the PIN instead of sending it), opens every page in the sidebar
and the first record of each list, edits the details of one class, and checks the change shows
in the class's history. The admin must be a superadmin, so every page is allowed.

Usage: python admin_smoke.py <base-url> <app-log-path> <admin-email>
"""

import html
import re
import sys
import time

import httpx


def csrf(text: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', text)
    if not match:
        sys.exit("No CSRF token on the page")
    return match.group(1)


def check(condition: bool, message: str) -> None:
    print(("ok    " if condition else "FAIL  ") + message)
    if not condition:
        sys.exit(1)


def field(text: str, name: str) -> str:
    """The value of an input or textarea named `name`."""
    match = re.search(rf'name="{name}"[^>]*value="([^"]*)"', text)
    return html.unescape(match.group(1)) if match else ""


def textarea(text: str, name: str) -> str:
    match = re.search(rf'<textarea id="{name}"[^>]*>(.*?)</textarea>', text, re.S)
    return html.unescape(match.group(1)) if match else ""


def selected(text: str, name: str) -> str:
    """The chosen value of a <select>, or empty when nothing is chosen."""
    block = re.search(rf'<select id="{name}"[^>]*>(.*?)</select>', text, re.S)
    if not block:
        return ""
    match = re.search(r'<option value="(\d+)"\s+selected', block.group(1))
    return match.group(1) if match else ""


def main(base: str, log_path: str, email: str) -> None:
    client = httpx.Client(base_url=base, follow_redirects=True, timeout=10)

    page = client.get("/")
    check(page.url.path == "/login", "signed-out visitors are sent to /login")

    page = client.post("/login", data={"csrf_token": csrf(page.text), "email": email})
    check(page.url.path == "/login/code", "asking for a code shows the code page")

    pins: list[str] = []
    for _ in range(20):
        pins = re.findall(rf"PIN for {re.escape(email)} is (\d{{6}})", open(log_path).read())
        if pins:
            break
        time.sleep(0.5)
    check(bool(pins), "a PIN was issued for the admin")

    wrong = "111111" if pins[-1] == "000000" else "000000"
    page = client.post("/login/code", data={"csrf_token": csrf(page.text), "pin": wrong})
    check("not right" in page.text, "a wrong code is refused")

    page = client.post("/login/code", data={"csrf_token": csrf(page.text), "pin": pins[-1]})
    check(page.url.path == "/" and "Sign out" in page.text, "the right code signs in")

    old = client.get("/content", follow_redirects=False)
    check(old.status_code == 303 and old.headers.get("location") == "/classes",
          "the old /content address redirects to /classes")
    for path in ("/classes", "/articles", "/people", "/admins", "/search?q=ka", "/music", "/music/categories",
                 "/photo-gallery", "/video-gallery", "/art-forms", "/programmes",
                 "/people?kind=dance", "/people?kind=music", "/people?kind=producer", "/free/albums",
                 "/collections", "/products", "/media", "/media?unused=1", "/customers", "/orders", "/orders/new",
                 "/access", "/discounts", "/discounts/new", "/shipments", "/carts", "/revenue", "/revenue/rules", "/payouts", "/reviews",
                 "/feedback", "/certificates", "/insights/sales", "/insights/sales?period=this_year",
                 "/insights/catalogue", "/insights/visitors", "/site", "/settings/lists",
                 "/settings/lists/categories", "/settings/lists/countries", "/activity",
                 "/activity?view=content", "/activity?view=signins"):
        check(client.get(path).status_code == 200, f"{path} opens")
    check(client.get("/insights/sales.csv").headers.get("content-type", "").startswith("text/csv"),
          "the sales summary downloads as CSV")

    # open the first record of each list that has one (runs the MySQL queries behind each record page)
    for listing, pattern in (("/music", r'href="(/music/\d+)"'), ("/photo-gallery", r'href="(/photo-gallery/\d+)"'),
                             ("/video-gallery", r'href="(/video-gallery/\d+)"'),
                             ("/music/categories", r'href="(/music/categories/\d+)"'),
                             ("/collections", r'href="(/collections/\d+)"'), ("/products", r'href="(/products/\d+)"'),
                             ("/media", r'href="(/media/\d+)"'), ("/people", r'href="(/people/\d+)"'),
                             ("/customers", r'href="(/customers/\d+)"'), ("/orders", r'href="(/orders/\d+)"'),
                             ("/discounts", r'href="(/discounts/\d+)"'), ("/payouts?status=", r'href="(/payouts/\d+)"'),
                             ("/revenue/rules?active=", r'href="(/revenue/rules/\d+)"'),
                             ("/site", r'href="(/site/blocks/\d+)"'), ("/feedback?status=", r'href="(/feedback/\d+)"')):
        found = re.search(pattern, client.get(listing).text)
        if found:
            check(client.get(found.group(1)).status_code == 200, f"{found.group(1)} opens")

    listing = client.get("/classes").text
    match = re.search(r'href="/classes/(\d+)"', listing)
    check(match is not None, "the classes list has at least one class")
    class_id = match.group(1)

    details = client.get(f"/classes/{class_id}?tab=details").text
    check("Save details" in details, "a class opens on its Details tab")
    title = field(details, "title")
    new_title = title + " (CI edit)"
    saved = client.post(f"/classes/{class_id}/details", data={
        "csrf_token": csrf(details), "title": new_title,
        "short_description": textarea(details, "short_description"),
        "description": textarea(details, "description"),
        "status": "draft", "visibility": "public",
        "teacher_id": selected(details, "teacher_id"),
        "area_id": selected(details, "area_id"),
        "level_id": selected(details, "level_id"),
        "category_id": selected(details, "category_id"),
    })
    check("Saved." in saved.text or "Nothing has changed." in saved.text, "the class details are saved")
    check("(CI edit)" in client.get(f"/classes/{class_id}?tab=details").text, "the new title is shown")

    history = client.get(f"/classes/{class_id}?tab=history").text
    check("changed" in history and "title" in history, "the change appears in the class history")

    for tab in ("videos", "pricing", "images", "people", "categories", "more", "sales", "reviews"):
        check(client.get(f"/classes/{class_id}?tab={tab}").status_code == 200, f"the {tab} tab opens")

    article = re.search(r'href="/articles/(\d+)"', client.get("/articles").text)
    if article:
        check(client.get(f"/articles/{article.group(1)}").status_code == 200, "an article opens")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
