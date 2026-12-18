import { NextResponse, type NextRequest } from "next/server";
import { PREVIEW_COOKIE, safePath } from "@/lib/preview";

/** /preview/exit?path=…: preview off for this browser, back to the live page. */
export const dynamic = "force-dynamic";

export function GET(request: NextRequest) {
  const path = safePath(request.nextUrl.searchParams.get("path"));
  const response = new NextResponse(null, { status: 303, headers: { "cache-control": "private, no-store", location: path } });
  response.cookies.delete(PREVIEW_COOKIE);
  return response;
}
