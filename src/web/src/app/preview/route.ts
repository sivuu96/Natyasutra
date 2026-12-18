import { NextResponse, type NextRequest } from "next/server";
import { checkPreview } from "@/lib/api";
import { PREVIEW_COOKIE, previewCookie, safePath } from "@/lib/preview";

/** /preview?path=…&token=… from the admin: check the token with the site API, keep it for this browser, open the
 * page. A bad or expired link gets a short page saying so, and preview stays off. */
export const dynamic = "force-dynamic";

const PRIVATE = { "cache-control": "private, no-store", "x-robots-tag": "noindex, nofollow" };

function escape(text: string): string {
  return text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

export async function GET(request: NextRequest) {
  const params = request.nextUrl.searchParams;
  const path = safePath(params.get("path"));
  const check = await checkPreview(params.get("token") ?? "");
  if (!check.ok) {
    const body = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex">`
      + `<title>Preview link</title></head><body style="font-family:sans-serif;max-width:40rem;margin:4rem auto">`
      + `<h1>This preview can't be opened</h1><p>${escape(check.detail)}</p>`
      + `<p><a href="${escape(path)}">Open the live page instead</a></p></body></html>`;
    return new NextResponse(body, { status: 401, headers: { ...PRIVATE, "content-type": "text/html; charset=utf-8" } });
  }
  // A relative Location: behind a proxy, Next's idea of its own host can differ from the one the browser used, and the
  // cookie would then be missing on the first page.
  const response = new NextResponse(null, { status: 303, headers: { ...PRIVATE, location: path } });
  const https = (request.headers.get("x-forwarded-proto") ?? request.nextUrl.protocol.replace(":", "")) === "https";
  response.cookies.set(PREVIEW_COOKIE, params.get("token")!, previewCookie(check.expires, https));
  return response;
}
