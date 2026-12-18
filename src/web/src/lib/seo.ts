/** What search engines and link previews see: metadata, the canonical redirect, the sitemap and JSON-LD.
 * Pure functions of the API's answers, so they are tested without a server (tests/seo.test.ts). */
import type { Metadata, MetadataRoute } from "next";
import type { PageInfo } from "./contract.gen";
import type { SitemapResponse } from "./sitemap.gen";
import { ABOUT_LINE, CONTACT, DEFAULT_DESCRIPTION, SITE_NAME } from "./site";

/** The site's own address, without a trailing slash (SITE_URL, read when the server runs). */
export function siteUrl(): string {
  return (process.env.SITE_URL ?? "https://www.natyasutra.com").replace(/\/+$/, "");
}

/** Templates whose pages are never indexed, whatever their query. */
const NOINDEX_TEMPLATES = new Set(["search"]);

/** The home page is the site's name, unless the team wrote a meta title for it (the API falls back to the
 * page's name, "Home", which is no title for a site). */
function homeTitle(page: PageInfo): string {
  return page.meta_title && page.meta_title !== page.title ? page.meta_title : SITE_NAME;
}

/** The page's <head>. A listing with filters, a page number or search words is a view of the canonical page,
 * so it says noindex (but follow) and points its canonical at the plain page. */
export function pageMetadata(page: PageInfo, query: [string, string][]): Metadata {
  const home = page.template === "home";
  const title = home ? homeTitle(page) : page.meta_title ?? page.title;
  const description = page.meta_description ?? DEFAULT_DESCRIPTION;
  const image = page.share_image?.type === "image" ? page.share_image : null;
  const images = image ? [{ url: image.url, alt: image.alt ?? title }] : undefined;
  const indexable = query.length === 0 && !NOINDEX_TEMPLATES.has(page.template);
  return {
    title: home ? { absolute: title } : title,
    description,
    alternates: { canonical: page.canonical_path },
    robots: indexable ? undefined : { index: false, follow: true },
    openGraph: {
      type: page.subject?.type === "article" ? "article" : "website",
      siteName: SITE_NAME,
      locale: "en_IN",
      title,
      description,
      url: page.canonical_path,
      images,
    },
    twitter: { card: image ? "summary_large_image" : "summary", title, description, images },
  };
}

/** Where to send a visitor who asked for ``address`` when the page lives at ``canonical``, or null to stay.
 * ``address`` is decoded (toAddress); the canonical path is too, so both compare as text. Only a same-site path
 * is followed: an API answer can never send visitors to another site. The query goes along. */
export function redirectTarget(address: string, canonical: string, query: [string, string][]): string | null {
  if (!canonical.startsWith("/") || canonical.startsWith("//") || canonical.includes("\\")) return null;
  const tidy = (p: string) => (p.length > 1 ? p.replace(/\/+$/, "") : p);
  if (tidy(canonical) === tidy(address)) return null;
  const qs = new URLSearchParams(query).toString();
  const path = encodeURI(canonical);
  return qs ? `${path}?${qs}` : path;
}

/** sitemap.xml from GET /api/sitemap: absolute addresses, with the date each last changed. */
export function sitemapEntries(sitemap: SitemapResponse, base: string = siteUrl()): MetadataRoute.Sitemap {
  return sitemap.pages.map((p) => ({
    url: base + encodeURI(p.path),
    lastModified: p.updated_on ?? undefined,
    changeFrequency: p.subject === null ? "daily" : "weekly",
    priority: p.path === "/" ? 1 : p.subject === null ? 0.8 : 0.6,
  }));
}

/** The paths robots.txt keeps crawlers out of: search results and the cart. */
// /preview: the team's preview links; /visitor: the mock visitor states (lib/visitor.ts)
export const DISALLOWED = ["/search", "/cart", "/preview", "/visitor"];

export function robotsFile(base: string = siteUrl()): MetadataRoute.Robots {
  return { rules: [{ userAgent: "*", allow: "/", disallow: DISALLOWED }], sitemap: `${base}/sitemap.xml` };
}

type JsonLd = Record<string, unknown>;

function organization(base: string): JsonLd {
  return {
    "@type": "Organization",
    name: SITE_NAME,
    url: `${base}/`,
    description: ABOUT_LINE,
    email: CONTACT.email,
    telephone: CONTACT.tel,
  };
}

/** Structured data for the page, where the API's answer holds enough for it: the organisation on the home page,
 * and the class, guru or article a page is about. Null for everything else. */
export function jsonLd(page: PageInfo, base: string = siteUrl()): JsonLd | null {
  const url = base + encodeURI(page.canonical_path);
  const description = page.meta_description ?? undefined;
  const image = page.share_image?.type === "image" ? page.share_image.url : undefined;
  const ctx = { "@context": "https://schema.org" };
  if (page.template === "home") return { ...ctx, ...organization(base) };
  switch (page.subject?.type) {
    case "class":
      return { ...ctx, "@type": "Course", name: page.subject.title, description: description ?? DEFAULT_DESCRIPTION,
               url, image, provider: organization(base) };
    case "guru":
      return { ...ctx, "@type": "Person", name: page.subject.title, description, url, image, jobTitle: "Guru" };
    case "article":
      return { ...ctx, "@type": "Article", headline: page.subject.title, description, url, image,
               publisher: organization(base) };
    default:
      return { ...ctx, "@type": "WebPage", name: page.title, description, url, image,
               isPartOf: { "@type": "WebSite", name: SITE_NAME, url: `${base}/` } };
  }
}

/** JSON-LD as the text of a <script>: "<" escaped, so a title can never close the script. */
export function jsonLdText(data: JsonLd): string {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}
