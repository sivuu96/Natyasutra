// @vitest-environment node
/** Seeing the site as a mock visitor state (lib/visitor.ts): the API client, the routes and the bar. */
import { renderToStaticMarkup } from "react-dom/server";
import { NextRequest } from "next/server";
import { composePage, composeUrl, fetchVisitorStates, forwardedParams } from "@/lib/api";
import { VISITOR_COOKIE, chosenState, type VisitorState } from "@/lib/visitor";
import { VisitorBar } from "@/components/layout/VisitorBar";
import { GET as choose } from "@/app/visitor/route";
import { GET as exit } from "@/app/visitor/exit/route";

const API = "http://127.0.0.1:8100";
const STATES: VisitorState[] = [
  { code: "new_visitor", label: "A new visitor", description: "Nothing is known.", depth: "none", confidence: 0.05,
    coherent: true },
  { code: "ready_to_enrol", label: "Ready to enrol", description: "Compared prices.", depth: "full", confidence: 0.75,
    coherent: true },
];

function answer(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

afterEach(() => vi.unstubAllGlobals());

describe("visitor helpers and the API client", () => {
  it("never take a visit from the address, only from the cookie", () => {
    expect(forwardedParams({ visit_id: "ready_to_enrol", q: "kathak" })).toEqual([["q", "kathak"]]);
    expect(composeUrl("/", {}, null, "ready_to_enrol")).toBe(`${API}/api/compose?path=%2F&visit_id=ready_to_enrol`);
  });

  it("know only the states the API offers", () => {
    expect(chosenState(STATES, "ready_to_enrol")?.label).toBe("Ready to enrol");
    expect(chosenState(STATES, "made_up")).toBeNull();
    expect(chosenState(null, "ready_to_enrol")).toBeNull();     // the mock is off
  });

  it("ask for a personalised page with the visit and keep nothing", async () => {
    const fetch = vi.fn().mockResolvedValue(answer(200, { page: {}, blocks: [] }));
    vi.stubGlobal("fetch", fetch);
    await composePage("/visit-a", {}, null, "beginner");
    expect(fetch.mock.calls[0][0]).toBe(`${API}/api/compose?path=%2Fvisit-a&visit_id=beginner`);
    expect(fetch.mock.calls[0][1]).toMatchObject({ cache: "no-store" });
    expect(fetch.mock.calls[0][1].next).toBeUndefined();
  });

  it("read the states, or null when the mock is off or the API is down", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(answer(200, { states: STATES })));
    expect(await fetchVisitorStates()).toEqual(STATES);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(answer(404, { detail: "Not found" })));
    expect(await fetchVisitorStates()).toBeNull();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("down")));
    expect(await fetchVisitorStates()).toBeNull();
  });
});

describe("/visitor", () => {
  it("keeps a state the API offers in a session cookie and opens the page", async () => {
    const fetch = vi.fn().mockResolvedValue(answer(200, { states: STATES }));
    vi.stubGlobal("fetch", fetch);
    const res = await choose(new NextRequest("https://www.natyasutra.test/visitor?state=ready_to_enrol&path=%2Fclasses%2Fadavus"));
    expect(fetch.mock.calls[0][0]).toBe(`${API}/api/visitor-states`);
    expect(res.status).toBe(303);
    expect(res.headers.get("location")).toBe("/classes/adavus");
    expect(res.headers.get("x-robots-tag")).toBe("noindex, nofollow");
    const cookie = res.cookies.get(VISITOR_COOKIE)!;
    expect(cookie.value).toBe("ready_to_enrol");
    expect(cookie).toMatchObject({ httpOnly: true, secure: true, sameSite: "lax", path: "/" });
    expect(res.headers.get("set-cookie")).not.toMatch(/Expires/);   // gone when the browser closes
  });

  it("is not found when the mock is off, and goes only to this site", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(answer(404, { detail: "Not found" })));
    const off = await choose(new NextRequest("https://www.natyasutra.test/visitor?state=ready_to_enrol&path=/"));
    expect(off.status).toBe(404);
    expect(off.cookies.get(VISITOR_COOKIE)).toBeUndefined();

    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () => answer(200, { states: STATES })));
    const unknown = await choose(new NextRequest("https://www.natyasutra.test/visitor?state=admin&path=/"));
    expect(unknown.status).toBe(404);
    const away = await choose(new NextRequest("https://www.natyasutra.test/visitor?state=new_visitor&path=https://evil.test"));
    expect(away.headers.get("location")).toBe("/");
  });
});

describe("/visitor/exit", () => {
  it("forgets the state and goes back to the page", () => {
    const res = exit(new NextRequest("https://www.natyasutra.test/visitor/exit?path=%2Fabout"));
    expect(res.status).toBe(303);
    expect(res.headers.get("location")).toBe("/about");
    expect(res.headers.get("set-cookie")).toMatch(new RegExp(`${VISITOR_COOKIE}=;.*Expires=Thu, 01 Jan 1970`));
  });
});

describe("the visitor bar", () => {
  const intent = { personalization_depth: "full" as const, overall_confidence: 0.75, is_coherent: true, top_dimensions: [] };

  it("says who, what the composer made of it, the other states and the way out", () => {
    const html = renderToStaticMarkup(<VisitorBar address="/classes/adavus" state={STATES[1]} states={STATES} intent={intent} />);
    expect(html).toContain("Seeing the site as: Ready to enrol.");
    expect(html).toContain("Confidence 75%, fully personalised.");
    expect(html).toContain('href="/visitor?state=new_visitor&amp;path=%2Fclasses%2Fadavus"');
    expect(html).not.toContain("state=ready_to_enrol");          // the current one is not a link
    expect(html).toContain('href="/visitor/exit?path=%2Fclasses%2Fadavus"');
  });

  it("says when mixed signals leave the page as it is", () => {
    const html = renderToStaticMarkup(<VisitorBar address="/" state={STATES[0]} states={STATES}
                                                  intent={{ ...intent, is_coherent: false, overall_confidence: 0.7 }} />);
    expect(html).toContain("nothing personalised (mixed signals)");
  });
});
