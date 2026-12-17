/** The site API client (docs/page-composer.md). Server-side only: the browser never calls the API. */
import "server-only";
import { cache } from "react";
import type { ComposeResponse } from "./contract.gen";
import type { SitemapResponse } from "./sitemap.gen";

export type SearchParams = Record<string, string | string[] | undefined>;

export type ComposeResult = { found: true; page: ComposeResponse } | { found: false };

export class SiteApiError extends Error {}

/** Query parameters the website never forwards: Next's own, and visits (not tracked yet). */
const NOT_FORWARDED = new Set(["path", "visit_id"]);

export function apiBase(): string {
  return (process.env.SITE_API_URL ?? "http://127.0.0.1:8100").replace(/\/+$/, "");
}

/** The address a catch-all route's segments stand for: [] is "/", ["classes", "adavus"] is "/classes/adavus". */
export function toAddress(segments: string[] | undefined): string {
  return "/" + (segments ?? []).map((s) => {
    try { return decodeURIComponent(s); } catch { return s; }   // a stray "%" is not an error page
  }).join("/");
}

/** The visitor's query (q, page and listing filters), as the API takes it. Repeated values keep the first. */
export function forwardedParams(searchParams: SearchParams): [string, string][] {
  const out: [string, string][] = [];
  for (const [name, value] of Object.entries(searchParams)) {
    const first = Array.isArray(value) ? value[0] : value;
    if (first !== undefined && first !== "" && !NOT_FORWARDED.has(name)) out.push([name, first]);
  }
  return out.sort(([a], [b]) => a.localeCompare(b));   // one cache entry per distinct query
}

export function composeUrl(address: string, searchParams: SearchParams = {}): string {
  const query = new URLSearchParams([["path", address], ...forwardedParams(searchParams)]);
  return `${apiBase()}/api/compose?${query}`;
}

async function fetchCompose(url: string): Promise<ComposeResult> {
  let response: Response;
  try {
    response = await fetch(url, {
      headers: { accept: "application/json" },
      next: { revalidate: 60 },               // the API says public, max-age=60 for pages without a visit
      signal: AbortSignal.timeout(10_000),
    });
  } catch (err) {
    throw new SiteApiError(`The site API could not be reached (${url}): ${String(err)}`);
  }
  if (response.status === 404) return { found: false };
  // 422: a parameter the API refuses (for example page=0). The visitor typed it, so it is "not found" to them.
  if (response.status === 422) return { found: false };
  if (!response.ok) throw new SiteApiError(`The site API answered ${response.status} for ${url}`);
  const page = (await response.json()) as ComposeResponse;
  if (!page || !Array.isArray(page.blocks) || !page.page) {
    throw new SiteApiError(`The site API's answer for ${url} is not a composed page`);
  }
  return { found: true, page };
}

const cachedCompose = cache((url: string) => fetchCompose(url));

/** The composed page at ``address``. Cached per request by its URL, so the page and its metadata make one call. */
export function composePage(address: string, searchParams: SearchParams = {}): Promise<ComposeResult> {
  return cachedCompose(composeUrl(address, searchParams));
}

/** Every page for sitemap.xml (GET /api/sitemap). Kept for ten minutes: new pages appear soon enough. */
export async function fetchSitemap(): Promise<SitemapResponse> {
  const url = `${apiBase()}/api/sitemap`;
  let response: Response;
  try {
    response = await fetch(url, { headers: { accept: "application/json" }, next: { revalidate: 600 },
                                  signal: AbortSignal.timeout(20_000) });
  } catch (err) {
    throw new SiteApiError(`The site API could not be reached (${url}): ${String(err)}`);
  }
  if (!response.ok) throw new SiteApiError(`The site API answered ${response.status} for ${url}`);
  const body = (await response.json()) as SitemapResponse;
  if (!body || !Array.isArray(body.pages)) throw new SiteApiError(`The site API's answer for ${url} is not a sitemap`);
  return body;
}
