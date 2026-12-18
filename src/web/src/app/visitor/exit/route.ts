import { NextResponse, type NextRequest } from "next/server";
import { safePath } from "@/lib/preview";
import { VISITOR_COOKIE } from "@/lib/visitor";

/** /visitor/exit?path=…: back to the site as everyone sees it. */
export const dynamic = "force-dynamic";

export function GET(request: NextRequest) {
  const path = safePath(request.nextUrl.searchParams.get("path"));
  const response = new NextResponse(null, { status: 303, headers: { "cache-control": "private, no-store", location: path } });
  response.cookies.delete(VISITOR_COOKIE);
  return response;
}
