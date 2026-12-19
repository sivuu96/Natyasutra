/** The site API client (studio/docs/page-composer.md). Server-side only: the browser never calls the API. */
import "server-only";
import { cache } from "react";
import type { ComposeResponse } from "./contract.gen";
import type { PreviewCheck } from "./preview";
import type { SitemapResponse } from "./sitemap.gen";
import type { VisitorState } from "./visitor";

export type SearchParams = Record<string, string | string[] | undefined>;

/** previewEnded: a preview was asked for but its link is no longer good, so this is the live page. */
export type ComposeResult = { found: true; page: ComposeResponse; previewEnded?: boolean }
  | { found: false; previewEnded?: boolean };

export class SiteApiError extends Error {}

/** Query parameters the website never forwards: Next's own, and visits and preview tokens, which come only from
 * their cookies (lib/visitor.ts, lib/preview.ts), never from an address someone can share. */
const NOT_FORWARDED = new Set(["path", "visit_id", "preview", "token"]);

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

export function composeUrl(address: string, searchParams: SearchParams = {}, previewToken?: string | null,
                           visitId?: string | null): string {
  const query = new URLSearchParams([["path", address], ...forwardedParams(searchParams)]);
  if (previewToken) query.set("preview", previewToken);
  if (visitId) query.set("visit_id", visitId);
  return `${apiBase()}/api/compose?${query}`;
}

/** private: a preview (drafts) or a visit (personalised); never kept. */
async function fetchCompose(url: string, preview = false, isPrivate = preview): Promise<ComposeResult> {
  let response: Response;
  try {
    response = await fetch(url, {
      headers: { accept: "application/json" },
      // The API says public, max-age=60 for pages without a visit. A preview holds drafts: never kept.
      ...(isPrivate ? { cache: "no-store" as const } : { next: { revalidate: 60 } }),
      signal: AbortSignal.timeout(10_000),
    });
  } catch (err) {
    throw new SiteApiError(`The site API could not be reached (${url}): ${String(err)}`);
  }
  if (response.status === 404) return { found: false };
  if (response.status === 401 && preview) return { found: false, previewEnded: true };
  // 422: a parameter the API refuses (for example page=0). The visitor typed it, so it is "not found" to them.
  if (response.status === 422) return { found: false };
  if (!response.ok) throw new SiteApiError(`The site API answered ${response.status} for ${url}`);
  const page = (await response.json()) as ComposeResponse;
  if (!page || !Array.isArray(page.blocks) || !page.page) {
    throw new SiteApiError(`The site API's answer for ${url} is not a composed page`);
  }
  return { found: true, page };
}

const cachedCompose = cache((url: string, preview: boolean, isPrivate: boolean) => fetchCompose(url, preview, isPrivate));

/** The composed page at ``address``. Cached per request by its URL, so the page and its metadata make one call.
 * With a preview token, drafts are included; if the token is no longer good, the live page, marked previewEnded.
 * With a visit id, the page is personalised for that visit (lib/visitor.ts). */
export async function composePage(address: string, searchParams: SearchParams = {},
                                  previewToken?: string | null, visitId?: string | null): Promise<ComposeResult> {
  const visit = !!visitId;
  if (!previewToken) return cachedCompose(composeUrl(address, searchParams, null, visitId), false, visit);
  const result = await cachedCompose(composeUrl(address, searchParams, previewToken, visitId), true, true);
  if (!result.previewEnded) return result;
  return { ...(await cachedCompose(composeUrl(address, searchParams, null, visitId), false, visit)),
           previewEnded: true };
}

async function fetchVisitorStatesOnce(): Promise<VisitorState[] | null> {
  try {
    const response = await fetch(`${apiBase()}/api/visitor-states`, {
      headers: { accept: "application/json" }, cache: "no-store", signal: AbortSignal.timeout(5_000) });
    if (!response.ok) return null;
    const body = (await response.json()) as { states?: VisitorState[] };
    return Array.isArray(body.states) ? body.states : null;
  } catch {
    return null;
  }
}

/** The mock's visitor states (GET /api/visitor-states), or null when the mock is off or the API can't say. */
export const fetchVisitorStates = cache(fetchVisitorStatesOnce);

/** Asks the site API whether a preview link's token is good (GET /api/preview). */
export async function checkPreview(token: string): Promise<PreviewCheck> {
  if (!token) return { ok: false, detail: "This is not a preview link." };
  const url = `${apiBase()}/api/preview?${new URLSearchParams({ token })}`;
  let response: Response;
  try {
    response = await fetch(url, { headers: { accept: "application/json" }, cache: "no-store",
                                  signal: AbortSignal.timeout(10_000) });
  } catch {
    return { ok: false, detail: "The site could not check the preview link. Please try again." };
  }
  const body = (await response.json().catch(() => ({}))) as { ok?: boolean; expires?: number; at?: string | null;
                                                              detail?: string };
  if (response.ok && body.ok && typeof body.expires === "number") {
    return { ok: true, expires: body.expires, at: body.at ?? null };
  }
  return { ok: false, detail: body.detail || "This preview link can't be used." };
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
