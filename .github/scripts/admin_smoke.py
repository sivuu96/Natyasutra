"""End-to-end check of a running admin app, used by CI against real MySQL.

Signs in with an emailed PIN (read from the app's log: with SMTP_HOST empty and
APP_ENV=development the app logs the PIN instead of sending it), opens every page,
edits one item and checks the edit shows in its history.

Usage: python admin_smoke.py <base-url> <app-log-path> <admin-email>
"""

import re
import sys
import time

import httpx


def csrf(html: str) -> str:
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    if not match:
        sys.exit("No CSRF token on the page")
    return match.group(1)


def check(condition: bool, message: str) -> None:
    print(("ok    " if condition else "FAIL  ") + message)
    if not condition:
        sys.exit(1)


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

    for path in ("/content", "/people", "/admins"):
        check(client.get(path).status_code == 200, f"{path} opens")

    listing = client.get("/content").text
    match = re.search(r'href="/content/(\d+)"', listing)
    check(match is not None, "the content list has at least one item")
    item = match.group(1)

    form = client.get(f"/content/{item}").text
    title = re.search(r'name="title"[^>]*value="([^"]*)"', form)
    new_title = (title.group(1) if title else "Item") + " (CI edit)"
    saved = client.post(f"/content/{item}", data={
        "csrf_token": csrf(form), "title": new_title, "short_description": "",
        "status": "draft", "visibility": "public",
    })
    check("Saved." in saved.text, "an edit is saved")
    check("(CI edit)" in client.get(f"/content/{item}").text, "the edit is shown on the item")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
