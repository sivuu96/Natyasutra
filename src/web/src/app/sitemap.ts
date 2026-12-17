import type { MetadataRoute } from "next";
import { fetchSitemap } from "@/lib/api";
import { sitemapEntries } from "@/lib/seo";

/** /sitemap.xml: every page the site API lists (GET /api/sitemap). Made when asked, not at build time, since the
 * build has no API; the API's answer is kept for ten minutes. One file holds up to 50,000 addresses, far more
 * than the site has; past that, split it with generateSitemaps. */
export const dynamic = "force-dynamic";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  return sitemapEntries(await fetchSitemap());
}
