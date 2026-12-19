"""Check the whole public site against its contract (studio/docs/page-composer.md), through the API and the website.

    python tools/site_check.py --api http://127.0.0.1:8100 --web http://127.0.0.1:3000

Standard library only, so it runs anywhere, against the demo (tools/demo_api.py and `next start`) or a real
deployment. It checks:

1. every fixed page the contract lists composes at its own address, renders, and is in the sitemap (but /search);
2. every route prefix the contract lists has pages in the sitemap;
3. every page in the sitemap composes with canonical_path equal to its path, renders with one h1, its canonical
   link and no noindex, and every picture on it loads;
4. /sitemap.xml lists exactly the API's sitemap, and robots.txt points to it;
5. redirects: a trailing slash, a guru by id alone or with another name (keeping the query), a slug in capitals
   (308 on a case-insensitive database, else 404);
6. not found: unknown addresses are 404 in the API and on the website, and not indexed;
7. search results and filtered listings are noindex, with the canonical on the plain page.

Exits 1 if anything is wrong, listing each problem.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

DOC = Path(__file__).resolve().parents[3] / "studio" / "docs" / "page-composer.md"
TIMEOUT = 30


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def get(url: str) -> tuple[int, dict[str, str], str]:
    try:
        r = OPENER.open(url, timeout=TIMEOUT)
        return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read().decode("utf-8", "replace")


def contract_routes(doc: Path = DOC) -> tuple[list[str], list[str]]:
    """The fixed pages and the subject route prefixes listed in the contract's "Which page a path is"."""
    text = doc.read_text(encoding="utf-8")
    section = text.split("## Which page a path is", 1)[1].split("\n## ", 1)[0]
    first = section.split("\n2. ", 1)[0]
    fixed = [p for p in re.findall(r"`(/[a-z0-9-]*)`", first)]
    prefixes: list[str] = []
    for row in (line.strip() for line in section.splitlines()):
        if not row.startswith("|") or row.startswith("|---") or "Address" in row:
            continue
        address = row.split("|")[2]
        for token in re.findall(r"`(/[^`]*)`", address):
            prefix = re.sub(r"/\{[^}]*\}.*$", "", token).rstrip("/")
            if prefix and prefix not in prefixes:
                prefixes.append(prefix)
    return fixed, prefixes


class Check:
    def __init__(self, api: str, web: str):
        self.api, self.web = api.rstrip("/"), web.rstrip("/")
        self.problems: list[str] = []
        self.counts: dict[str, int] = {}
        self.pictures: set[str] = set()

    def fail(self, what: str) -> None:
        self.problems.append(what)

    def count(self, what: str) -> None:
        self.counts[what] = self.counts.get(what, 0) + 1

    # -- the two servers ---------------------------------------------------------------------------------------

    def compose(self, path: str, **params: str) -> tuple[int, dict]:
        query = urllib.parse.urlencode({"path": path, **params})
        status, _, body = get(f"{self.api}/api/compose?{query}")
        return status, (json.loads(body) if status == 200 else {})

    def page(self, path: str) -> tuple[int, dict[str, str], str]:
        return get(self.web + urllib.parse.quote(path, safe="/?=&%-._~"))

    @staticmethod
    def head(body: str) -> dict:
        canonical = re.search(r'<link rel="canonical" href="([^"]*)"', body)
        robots = re.search(r'<meta name="robots" content="([^"]*)"', body)
        return {"h1": len(re.findall(r"<h1[\s>]", body)),
                "canonical": html.unescape(canonical.group(1)) if canonical else None,
                "robots": robots.group(1) if robots else "",
                "ld": re.findall(r'<script type="application/ld\+json">(.*?)</script>', body, re.S),
                "pictures": [html.unescape(s) for s in re.findall(r'<img[^>]* src="([^"]+)"', body)]}

    def location(self, headers: dict[str, str]) -> str:
        loc = headers.get("location", "")
        return loc[len(self.web):] if loc.startswith(self.web) else loc

    # -- the checks --------------------------------------------------------------------------------------------

    def run(self) -> int:
        fixed, prefixes = contract_routes()
        status, headers, body = get(f"{self.api}/api/sitemap")
        if status != 200:
            self.fail(f"GET /api/sitemap: {status}")
            return self.report()
        listed = [p["path"] for p in json.loads(body)["pages"]]
        if len(listed) != len(set(listed)):
            self.fail("the sitemap lists a page twice")
        site_url = self.robots()

        self.fixed_pages(fixed, set(listed))
        self.prefixes(prefixes, listed)
        for path in listed:
            self.listed_page(path, site_url)
        self.sitemap_xml(listed, site_url)
        self.redirects(listed)
        self.not_found()
        self.noindex_views()
        self.load_pictures()
        return self.report()

    def robots(self) -> str:
        status, _, body = self.page("/robots.txt")
        match = re.search(r"^Sitemap: (\S+)/sitemap\.xml$", body, re.M)
        if status != 200 or not match:
            self.fail(f"/robots.txt: {status}, or no Sitemap line")
            return self.web
        if "Disallow: /search" not in body:
            self.fail("/robots.txt does not keep crawlers out of /search")
        self.count("robots.txt")
        return match.group(1)

    def fixed_pages(self, fixed: list[str], listed: set[str]) -> None:
        if len(fixed) < 10:
            self.fail(f"read only {len(fixed)} fixed pages from {DOC.name}: has the section changed?")
        for path in fixed:
            status, data = self.compose(path)
            if status != 200 or data["page"]["canonical_path"] != path:
                self.fail(f"fixed page {path}: API {status}, canonical {data.get('page', {}).get('canonical_path')}")
                continue
            if path == "/search":
                if path in listed:
                    self.fail("/search is in the sitemap")
            elif path not in listed:
                self.fail(f"fixed page {path} is not in the sitemap")
            self.count("fixed pages in the contract")

    def prefixes(self, prefixes: list[str], listed: list[str]) -> None:
        if len(prefixes) < 10:
            self.fail(f"read only {len(prefixes)} route prefixes from {DOC.name}: has the table changed?")
        for prefix in prefixes:
            pages = [p for p in listed if p.startswith(prefix + "/")]
            if not pages:
                self.fail(f"no page under {prefix}/ in the sitemap (the contract lists the route)")
            else:
                self.count("route prefixes with pages")

    def listed_page(self, path: str, site_url: str) -> None:
        status, data = self.compose(path)
        if status != 200:
            self.fail(f"{path}: the API answers {status}")
            return
        if data["page"]["canonical_path"] != path:
            self.fail(f"{path}: canonical_path is {data['page']['canonical_path']}")
        status, _, body = self.page(path)
        if status != 200:
            self.fail(f"{path}: the website answers {status}")
            return
        h = self.head(body)
        want = {site_url + path, site_url + path.rstrip("/")}
        if h["h1"] != 1:
            self.fail(f"{path}: {h['h1']} h1")
        if h["canonical"] not in want:
            self.fail(f"{path}: canonical link {h['canonical']}")
        if "noindex" in h["robots"]:
            self.fail(f"{path}: noindex, but it is in the sitemap")
        for ld in h["ld"]:
            try:
                json.loads(ld)
            except ValueError:
                self.fail(f"{path}: JSON-LD that does not parse")
        self.pictures.update(urllib.parse.urljoin(self.web + path, src) for src in h["pictures"])
        self.count("sitemap pages composed and rendered")

    def sitemap_xml(self, listed: list[str], site_url: str) -> None:
        status, _, body = self.page("/sitemap.xml")
        if status != 200:
            self.fail(f"/sitemap.xml: {status}")
            return
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [u.findtext("s:loc", namespaces=ns) for u in ET.fromstring(body).findall("s:url", ns)]
        expected = [site_url + urllib.parse.quote(p, safe="/-._~") for p in listed]
        if sorted(locs) != sorted(expected):
            missing, extra = set(expected) - set(locs), set(locs) - set(expected)
            self.fail(f"/sitemap.xml differs from the API's: missing {sorted(missing)[:5]}, extra {sorted(extra)[:5]}")
        else:
            self.count("sitemap.xml addresses")

    def redirect(self, asked: str, expected: str, *, may_404: bool = False) -> None:
        status, headers, _ = self.page(asked)
        if status == 404 and may_404:
            self.count("capitals: not found (a case-sensitive database)")
            return
        if status not in (301, 308) or self.location(headers) != expected:
            self.fail(f"redirect {asked}: {status} to {self.location(headers) or '-'}, expected 308 to {expected}")
        else:
            self.count("redirects")

    def redirects(self, listed: list[str]) -> None:
        subject_pages = [p for p in listed if p.count("/") >= 2]
        for path in subject_pages:
            self.redirect(path + "/", path)
        gurus = [p for p in listed if re.match(r"^/gurus/\d+-", p)]
        for path in gurus:
            gid = path.split("/")[2].split("-")[0]
            self.redirect(f"/gurus/{gid}", path)
            self.redirect(f"/gurus/{gid}-someone-else?x=1", path + "?x=1")
            status, data = self.compose(f"/gurus/{gid}")
            if status != 200 or data["page"]["canonical_path"] != path:
                self.fail(f"/gurus/{gid}: the API gives {status}, canonical {data.get('page', {}).get('canonical_path')}")
        for path in [p for p in subject_pages if not p.startswith("/gurus/")][:5]:
            prefix, _, slug = path.rpartition("/")
            if slug.upper() != slug:
                self.redirect(f"{prefix}/{slug.upper()}", path, may_404=True)

    def not_found(self) -> None:
        for path in ("/classes/no-such-page-at-all", "/no/such/page", "/gurus/999999999"):
            status, _ = self.compose(path)
            if status != 404:
                self.fail(f"{path}: the API answers {status}, not 404")
            status, _, body = self.page(path)
            if status != 404 or "noindex" not in body:
                self.fail(f"{path}: the website answers {status}{'' if 'noindex' in body else ', without noindex'}")
            else:
                self.count("not-found addresses")

    def noindex_views(self) -> None:
        for path, query, canonical in (("/search", "?q=a", "/search"), ("/dance-classes", "?page=2", "/dance-classes"),
                                       ("/dance-classes", "?cost=free", "/dance-classes")):
            status, _, body = self.page(path + query)
            h = self.head(body)
            if status != 200 or "noindex" not in h["robots"] or not (h["canonical"] or "").endswith(canonical):
                self.fail(f"{path}{query}: {status}, robots {h['robots']!r}, canonical {h['canonical']}")
            else:
                self.count("noindex views")

    def load_pictures(self) -> None:
        for url in sorted(self.pictures):
            if not url.startswith(("http://", "https://")):
                continue
            try:
                with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
                    ok = r.status == 200 and r.headers.get("content-type", "").startswith("image/")
            except (urllib.error.URLError, OSError) as e:
                ok, r = False, e
            if ok:
                self.count("pictures that load")
            else:
                self.fail(f"picture {url} does not load")

    def report(self) -> int:
        for what, n in self.counts.items():
            print(f"ok  {n:4d}  {what}")
        for p in self.problems:
            print(f"FAIL  {p}")
        print("all good" if not self.problems else f"{len(self.problems)} problems")
        return 1 if self.problems else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--api", default="http://127.0.0.1:8100")
    parser.add_argument("--web", default="http://127.0.0.1:3000")
    args = parser.parse_args()
    return Check(args.api, args.web).run()


if __name__ == "__main__":
    sys.exit(main())
