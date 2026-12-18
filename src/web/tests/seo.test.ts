import { readFileSync } from "node:fs";
import { join } from "node:path";
import { DISALLOWED, jsonLd, jsonLdText, pageMetadata, redirectTarget, robotsFile, sitemapEntries } from "@/lib/seo";
import type { SitemapResponse } from "@/lib/sitemap.gen";
import { DEFAULT_DESCRIPTION } from "@/lib/site";
import { FIXTURES, fixture } from "./fixtures";

const BASE = "https://www.example.org";
/** GET /api/sitemap for the demo site (written by src/api/tests/test_web_fixtures.py). */
const SITEMAP = JSON.parse(readFileSync(join(__dirname, "sitemap.json"), "utf-8")) as SitemapResponse;

describe("metadata", () => {
  it("gives every page a title, a description and its canonical address", () => {
    for (const name of FIXTURES) {
      const { page } = fixture(name);
      const meta = pageMetadata(page, []);
      expect(meta.title, name).toBeTruthy();
      expect(meta.description, name).toBeTruthy();
      expect(meta.alternates?.canonical, name).toBe(page.canonical_path);
    }
  });

  it("uses the page's own description, or the site's", () => {
    expect(pageMetadata(fixture("guru").page, []).description).toBe("Leela Samson teaches.");
    expect(pageMetadata(fixture("about").page, []).description).toBe(DEFAULT_DESCRIPTION);
  });

  it("indexes plain pages, but not search results or filtered and paged listings", () => {
    expect(pageMetadata(fixture("class").page, []).robots).toBeUndefined();
    expect(pageMetadata(fixture("search").page, []).robots).toEqual({ index: false, follow: true });
    const filtered = pageMetadata(fixture("dance-classes").page, [["cost", "free"]]);
    expect(filtered.robots).toEqual({ index: false, follow: true });
    expect(filtered.alternates?.canonical).toBe("/dance-classes");   // still points at the plain listing
    expect(pageMetadata(fixture("dance-classes").page, [["page", "2"]]).robots).toEqual({ index: false, follow: true });
  });

  it("describes articles as articles for link previews, and names the site", () => {
    const og = pageMetadata(fixture("article").page, []).openGraph as Record<string, unknown>;
    expect(og.type).toBe("article");
    expect(og.siteName).toBe("NatyaSutra");
    expect((pageMetadata(fixture("class").page, []).openGraph as Record<string, unknown>).type).toBe("website");
  });

  it("uses a large preview card only with a picture to show", () => {
    const page = fixture("class").page;
    expect(pageMetadata(page, []).twitter).toMatchObject({ card: "summary" });
    const withImage = { ...page, share_image: { kind: "media" as const, type: "image" as const,
      url: "https://media.example.org/a.webp", alt: null, key: "a.webp" } };
    expect(pageMetadata(withImage, []).twitter).toMatchObject({ card: "summary_large_image" });
    expect(pageMetadata(withImage, []).openGraph?.images).toEqual([{ url: "https://media.example.org/a.webp",
                                                                      alt: "Adavus" }]);
  });

  it("gives the home page the site's name alone as its title", () => {
    expect(pageMetadata(fixture("home").page, []).title).toEqual({ absolute: "NatyaSutra" });
  });
});

describe("redirectTarget", () => {
  it("stays when the page is asked for at its own address", () => {
    expect(redirectTarget("/classes/adavus", "/classes/adavus", [])).toBeNull();
    expect(redirectTarget("/", "/", [])).toBeNull();
    expect(redirectTarget("/classes/adavus/", "/classes/adavus", [])).toBeNull();   // Next drops the slash first
  });

  it("sends another address to the canonical one, with the visitor's query", () => {
    expect(redirectTarget("/gurus/1", "/gurus/1-leela-samson", [])).toBe("/gurus/1-leela-samson");
    expect(redirectTarget("/classes/ADAVUS", "/classes/adavus", [["page", "2"], ["q", "a b"]]))
      .toBe("/classes/adavus?page=2&q=a+b");
  });

  it("encodes a canonical path that is not plain ASCII", () => {
    expect(redirectTarget("/pages/x", "/pages/nṛtta", [])).toBe("/pages/n%E1%B9%9Btta");
    expect(redirectTarget("/pages/nṛtta", "/pages/nṛtta", [])).toBeNull();   // the address is decoded too
  });

  it("never follows a canonical path off the site", () => {
    for (const bad of ["https://evil.example/x", "//evil.example/x", "/\\evil.example", "", "classes/x"]) {
      expect(redirectTarget("/classes/x", bad, []), bad).toBeNull();
    }
  });
});

describe("sitemap and robots", () => {
  it("lists every page the API lists, absolute, with when it last changed", () => {
    const entries = sitemapEntries(SITEMAP, BASE);
    expect(entries).toHaveLength(SITEMAP.pages.length);
    const urls = entries.map((e) => e.url);
    expect(urls).toContain(`${BASE}/`);
    expect(urls).toContain(`${BASE}/classes/adavus`);
    expect(urls).toContain(`${BASE}/gurus/1-leela-samson`);
    expect(urls.every((u) => u.startsWith(`${BASE}/`))).toBe(true);
    expect(urls.some((u) => u.includes("/search"))).toBe(false);
    expect(entries.find((e) => e.url === `${BASE}/classes/adavus`)?.lastModified).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(entries.find((e) => e.url === `${BASE}/`)?.priority).toBe(1);
  });

  it("covers every demo page except search results", () => {
    const listed = new Set(SITEMAP.pages.map((p) => p.path));
    for (const name of FIXTURES) {
      const { page } = fixture(name);
      if (page.template !== "search") expect(listed.has(page.canonical_path), name).toBe(true);
    }
  });

  it("keeps crawlers out of results and the cart, and points them at the sitemap", () => {
    const robots = robotsFile(BASE);
    expect(robots.sitemap).toBe(`${BASE}/sitemap.xml`);
    expect(robots.rules).toEqual([{ userAgent: "*", allow: "/", disallow: DISALLOWED }]);
    expect(DISALLOWED).toEqual(expect.arrayContaining(["/search", "/cart", "/preview", "/visitor"]));
  });
});

describe("structured data", () => {
  it("describes the organisation, classes, gurus, articles and every other page", () => {
    expect(jsonLd(fixture("home").page, BASE)).toMatchObject({ "@type": "Organization", url: `${BASE}/` });
    expect(jsonLd(fixture("class").page, BASE)).toMatchObject({
      "@type": "Course", name: "Adavus", url: `${BASE}/classes/adavus`, provider: { "@type": "Organization" } });
    expect(jsonLd(fixture("guru").page, BASE)).toMatchObject({ "@type": "Person", name: "Leela Samson" });
    expect(jsonLd(fixture("article").page, BASE)).toMatchObject({ "@type": "Article", headline: "Why adavus matter" });
    expect(jsonLd(fixture("about").page, BASE)).toMatchObject({
      "@type": "WebPage", url: `${BASE}${fixture("about").page.canonical_path}`, isPartOf: { "@type": "WebSite" } });
  });

  it("cannot close its script tag", () => {
    const text = jsonLdText({ name: "</script><script>alert(1)</script>" });
    expect(text).not.toContain("<");
    expect(JSON.parse(text).name).toBe("</script><script>alert(1)</script>");
  });
});
