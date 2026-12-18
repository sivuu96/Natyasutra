import { NextResponse, type NextRequest } from "next/server";
import { fetchVisitorStates } from "@/lib/api";
import { safePath } from "@/lib/preview";
import { VISITOR_COOKIE, chosenState, visitorCookie } from "@/lib/visitor";

/** /visitor?state=…&path=…: see the site as one of the mock's visitor states (lib/visitor.ts). Not found unless
 * the site API's mock intent is on, or for a state it doesn't offer. */
export const dynamic = "force-dynamic";

const PRIVATE = { "cache-control": "private, no-store", "x-robots-tag": "noindex, nofollow" };

export async function GET(request: NextRequest) {
  const params = request.nextUrl.searchParams;
  const state = chosenState(await fetchVisitorStates(), params.get("state"));
  if (!state) {
    return new NextResponse("Not found", { status: 404, headers: { ...PRIVATE, "content-type": "text/plain" } });
  }
  const response = new NextResponse(null, { status: 303, headers: { ...PRIVATE, location: safePath(params.get("path")) } });
  const https = (request.headers.get("x-forwarded-proto") ?? request.nextUrl.protocol.replace(":", "")) === "https";
  response.cookies.set(VISITOR_COOKIE, state.code, visitorCookie(https));
  return response;
}
