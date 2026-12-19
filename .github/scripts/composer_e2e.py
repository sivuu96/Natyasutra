"""End-to-end check of the page composer (studio/docs/composer-verification.md).

admin: create a draft page in the pages tree and edit it -> the layout preview gives a signed link -> the website
shows the draft with the preview bar -> publish in the admin -> GET /api/compose answers -> the website renders it
with the right <title>, description, canonical, JSON-LD and sitemap entry, and redirects non-canonical addresses.

Needs the three apps running on one database, with PREVIEW_SECRET == SITE_API_PREVIEW_SECRET, SITE_URL pointing at
the website and SMTP_HOST empty (so the sign-in PIN is written to the admin's log):

  python composer_e2e.py --admin http://127.0.0.1:8000 --api http://127.0.0.1:8101 --web http://127.0.0.1:3001 \
      --log /tmp/admin.log --email someone@example.com
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time

import httpx

ORIGIN = "https://www.natyasutra.com"   # the website's SITE_URL default, used in canonical links
results: list[tuple[bool, str]] = []


def check(ok: bool, what: str) -> bool:
    results.append((bool(ok), what))
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    return bool(ok)


def csrf(text: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', text).group(1)


def sign_in(admin: httpx.Client, log_path: str, email: str) -> None:
    page = admin.get("/login")
    page = admin.post("/login", data={"csrf_token": csrf(page.text), "email": email})
    pins: list[str] = []
    for _ in range(20):
        pins = re.findall(rf"PIN for {re.escape(email)} is (\d{{6}})", open(log_path).read())
        if pins:
            break
        time.sleep(0.5)
    page = admin.post("/login/code", data={"csrf_token": csrf(page.text), "pin": pins[-1]})
    check(page.url.path == "/" and "Sign out" in page.text, "admin: signed in")


def noindex(html: str) -> bool:
    return re.search(r'<meta name="robots" content="[^"]*noindex', html) is not None


def main(admin_url: str, api: str, web: str, log_path: str, email: str, template_id: int) -> int:
    admin = httpx.Client(base_url=admin_url, follow_redirects=True, timeout=30)
    sign_in(admin, log_path, email)

    # 1. create a page in the admin (a draft), then edit it
    title = f"E2E Verification {int(time.time())}"
    form = admin.get("/pages/new")
    page = admin.post("/pages/new", data={"csrf_token": csrf(form.text), "title": title, "visibility": "public",
                                          "short_description": "Draft summary.",
                                          "description": "<p>First draft.</p>", "parent_id": "",
                                          "collection_id": ""})
    m = re.search(r"/pages/(\d+)$", str(page.url))
    if not check(m is not None and "not live until you publish" in page.text, "admin: page created as a draft"):
        return 1
    item_id = int(m.group(1))
    summary = "A page made by the end-to-end check, to prove the composer path."
    page = admin.post(f"/pages/{item_id}", data={"csrf_token": csrf(page.text), "title": title,
                                                 "visibility": "public", "short_description": summary,
                                                 "description": "<p>Body written in the admin.</p>",
                                                 "parent_id": "", "collection_id": ""})
    check("Saved." in page.text, "admin: page edited (summary and text)")
    path = "/pages/" + re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")

    # 2. a draft is not public
    r = httpx.get(f"{api}/api/compose", params={"path": path})
    check(r.status_code == 404, f"api: draft {path} is 404 without a token ({r.status_code})")

    # 3. the signed preview link from the admin's layout preview
    page = admin.get(f"/site/layouts/{template_id}/preview", params={"path": path})
    link = re.search(r'href="([^"]*/preview\?[^"]+)"', page.text)
    if not check(link is not None, "admin: layout preview offers 'Open the preview on the site'"):
        return 1
    preview_url = link.group(1).replace("&amp;", "&")
    check(preview_url.startswith(web + "/preview?"), "admin: the link points at the website's /preview")
    token = httpx.URL(preview_url).params["token"]
    r = httpx.get(f"{api}/api/compose", params={"path": path, "preview": token})
    check(r.status_code == 200, f"api: the draft composes with the signed token ({r.status_code})")
    viewer = httpx.Client(timeout=60)
    r = viewer.get(preview_url, follow_redirects=False)
    check(r.status_code in (303, 307) and r.headers.get("location", "").endswith(path)
          and "ns_preview" in r.headers.get("set-cookie", ""),
          f"web: /preview sets the preview cookie and redirects to the page ({r.status_code})")
    r = viewer.get(web + path)
    check(r.status_code == 200 and "data-preview-bar" in r.text and title in r.text,
          f"web: the draft renders with the preview bar ({r.status_code})")
    check(noindex(r.text), "web: the preview is noindex")
    check(httpx.get(web + path, timeout=60).status_code == 404, "web: without the cookie the draft is 404")

    # 4. publish in the admin
    page = admin.get(f"/pages/{item_id}")
    page = admin.post(f"/items/{item_id}/publish", data={"csrf_token": csrf(page.text), "action": "now",
                                                        "back": f"/pages/{item_id}"})
    check("live on the site" in page.text, "admin: Publish now")

    # 5. GET /api/compose
    r = httpx.get(f"{api}/api/compose", params={"path": path})
    check(r.status_code == 200, f"api: the published page composes ({r.status_code})")
    spec = r.json() if r.status_code == 200 else {"page": {}, "blocks": []}
    check(spec["page"].get("canonical_path") == path, f"api: canonical_path is {spec['page'].get('canonical_path')}")
    check(title in json.dumps(spec["page"]), "api: the title is in the page spec")
    check(len(spec["blocks"]) > 0, f"api: {len(spec['blocks'])} blocks composed")
    check(path in httpx.get(f"{api}/api/sitemap").text, "api: the page is in /api/sitemap")

    # 6. the website; it caches compose answers (404s too) for up to 60 s
    fresh = httpx.Client(timeout=60)
    started = time.time()
    while True:
        r = fresh.get(web + path)
        if r.status_code == 200 or time.time() - started > 90:
            break
        time.sleep(5)
    check(r.status_code == 200, f"web: the published page renders ({r.status_code}, after {int(time.time() - started)} s)")
    html = r.text
    check(re.search(rf"<title>[^<]*{re.escape(title)}[^<]*</title>", html) is not None, "web: <title> has the title")
    check(f'<meta name="description" content="{summary}"' in html, "web: meta description is the admin's summary")
    check(f'<link rel="canonical" href="{ORIGIN}{path}"' in html, "web: canonical link")
    check(not noindex(html), "web: indexable (no noindex)")
    check(re.search(r"<h1[^>]*>(<[^>]+>)*" + re.escape(title), html) is not None, "web: the h1 is the title")
    check("application/ld+json" in html, "web: JSON-LD present")
    check("data-preview-bar" not in html, "web: no preview bar for a visitor")
    check("Body written in the admin." in html, "web: the body text from the admin")
    shouted = "/pages/" + path.removeprefix("/pages/").upper()
    r = fresh.get(web + shouted, follow_redirects=False)
    check(r.status_code == 308 and r.headers.get("location", "").endswith(path),
          f"web: slug in capitals -> {r.status_code} {r.headers.get('location')}")
    r = fresh.get(web + path + "/", follow_redirects=False)
    check(r.status_code == 308 and r.headers.get("location", "").rstrip("/").endswith(path),
          f"web: trailing slash -> {r.status_code} {r.headers.get('location')}")

    # the website keeps the sitemap for 600 s (src/web/src/lib/api.ts), so a new page is listed within ~10 minutes
    started = time.time()
    while True:
        listed = f"{ORIGIN}{path}" in fresh.get(web + "/sitemap.xml").text
        if listed or time.time() - started > 660:
            break
        time.sleep(15)
    check(listed, f"web: sitemap.xml lists the page (after {int(time.time() - started)} s; it is cached for 600 s)")

    # 7. unpublish: gone from the API again
    page = admin.get(f"/pages/{item_id}")
    admin.post(f"/items/{item_id}/publish", data={"csrf_token": csrf(page.text), "action": "unpublish",
                                                  "back": f"/pages/{item_id}"})
    r = httpx.get(f"{api}/api/compose", params={"path": path})
    check(r.status_code == 404, f"api: unpublished again -> {r.status_code}")

    failed = [what for ok, what in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--admin", default="http://127.0.0.1:8000")
    parser.add_argument("--api", default="http://127.0.0.1:8101")
    parser.add_argument("--web", default="http://127.0.0.1:3001")
    parser.add_argument("--log", required=True, help="the admin's log, where the sign-in PIN is written")
    parser.add_argument("--email", required=True)
    parser.add_argument("--template", type=int, default=26, help="the id of the Page layout (cms_page_template)")
    args = parser.parse_args()
    sys.exit(main(args.admin, args.api, args.web, args.log, args.email, args.template))
