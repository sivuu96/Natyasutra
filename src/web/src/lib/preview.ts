/** Previews: the team sees drafts on the real site through a signed link from the admin (app/preview_token.py).
 *
 * The admin links to /preview?path=…&token=…. That route asks the site API whether the token is good
 * (GET /api/preview), keeps it in an httpOnly cookie for this browser until it expires, and opens the page. While
 * the cookie is there, pages pass the token to GET /api/compose, which then shows drafts; nothing is cached, and a
 * bar at the top says it is a preview, with a way out (/preview/exit). The website never checks the signature
 * itself: only the admin and the API know the secret. */

export const PREVIEW_COOKIE = "ns_preview";

/** Where to go after turning preview on or off: an address on this site only, never another site. */
export function safePath(path: string | null | undefined): string {
  const p = (path ?? "").trim();
  if (!p.startsWith("/") || p.startsWith("//") || p.startsWith("/\\") || /[\u0000-\u001f]/.test(p)) return "/";
  return p;
}

/** The moment a token shows the site at ("2027-01-01T09:00", India time), read without checking it: for the
 * preview bar's words only. The API checks the token on every page. */
export function previewMoment(token: string | null | undefined): string | null {
  const payload = (token ?? "").split(".")[1];
  if (!payload) return null;
  try {
    const json = JSON.parse(atob(payload.replace(/-/g, "+").replace(/_/g, "/"))) as { at?: unknown };
    return typeof json.at === "string" ? json.at : null;
  } catch {
    return null;
  }
}

export type PreviewCheck = { ok: true; expires: number; at: string | null } | { ok: false; detail: string };

/** The cookie that keeps a checked token, until the token itself expires. */
export function previewCookie(expires: number, secure: boolean) {
  return { httpOnly: true, secure, sameSite: "lax" as const, path: "/", expires: new Date(expires * 1000) };
}
