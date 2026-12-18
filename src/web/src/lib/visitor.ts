/** Seeing the site as a made-up visitor, to try personalisation before the intent engine exists.
 *
 * Only when the site API runs its mock intent provider (SITE_API_INTENT=mock, site_api/intent.py): then
 * GET /api/visitor-states lists six visitor states, and /visitor?state=…&path=… keeps the chosen one in a cookie
 * for this browser. Pages send it to GET /api/compose as visit_id, are never cached, and show a bar to switch
 * state or leave (/visitor/exit). With the mock off the API answers 404, /visitor is a 404, and the cookie is
 * ignored: the live site can't be steered this way. */

export const VISITOR_COOKIE = "ns_visitor";

export type VisitorState = {
  code: string;
  label: string;
  description: string;
  depth: "none" | "hints" | "partial" | "full";
  confidence: number;
  coherent: boolean;
};

/** A session cookie: it goes when the browser closes. */
export function visitorCookie(secure: boolean) {
  return { httpOnly: true, secure, sameSite: "lax" as const, path: "/" };
}

/** The state a cookie names, if the API offers it. */
export function chosenState(states: VisitorState[] | null, code: string | null | undefined): VisitorState | null {
  if (!states || !code) return null;
  return states.find((s) => s.code === code) ?? null;
}
