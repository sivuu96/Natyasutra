// @vitest-environment node
/** Previews through a signed link from the admin (lib/preview.ts): the routes, the API client and the bar. */
import { renderToStaticMarkup } from "react-dom/server";
import { NextRequest } from "next/server";
import { composePage, composeUrl, forwardedParams } from "@/lib/api";
import { PREVIEW_COOKIE, previewMoment, safePath } from "@/lib/preview";
import { PreviewBar } from "@/components/layout/PreviewBar";
import { GET as open } from "@/app/preview/route";
import { GET as exit } from "@/app/preview/exit/route";

const API = "http://127.0.0.1:8100";
const payload = (o: object) => Buffer.from(JSON.stringify(o)).toString("base64url");
const TOKEN = `v1.${payload({ by: 1, exp: 4102444800, at: "2027-01-01T09:00" })}.sig`;

function answer(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

afterEach(() => vi.unstubAllGlobals());

describe("preview helpers", () => {
  it("go back only to an address on this site", () => {
    expect(safePath("/classes/adavus?x=1")).toBe("/classes/adavus?x=1");
    for (const bad of ["https://evil.test/", "//evil.test", "/\\evil.test", "classes", "", null, "/a\nb"]) {
      expect(safePath(bad)).toBe("/");
    }
  });

  it("read the moment a token shows, without trusting it", () => {
    expect(previewMoment(TOKEN)).toBe("2027-01-01T09:00");
    expect(previewMoment(`v1.${payload({ by: 1, exp: 1 })}.s`)).toBeNull();
    expect(previewMoment("rubbish")).toBeNull();
  });

  it("never forward a token from the address, only from the cookie", () => {
    expect(forwardedParams({ preview: "x", token: "y", q: "kathak" })).toEqual([["q", "kathak"]]);
    expect(composeUrl("/", { preview: "x" })).toBe(`${API}/api/compose?path=%2F`);
    expect(composeUrl("/", {}, "tok")).toBe(`${API}/api/compose?path=%2F&preview=tok`);
  });
});

describe("the API client in a preview", () => {
  it("asks with the token and keeps nothing", async () => {
    const fetch = vi.fn().mockResolvedValue(answer(200, { page: {}, blocks: [] }));
    vi.stubGlobal("fetch", fetch);
    const result = await composePage("/draft-a", {}, "tok-a");
    expect(result.found).toBe(true);
    expect(fetch.mock.calls[0][0]).toBe(`${API}/api/compose?path=%2Fdraft-a&preview=tok-a`);
    expect(fetch.mock.calls[0][1]).toMatchObject({ cache: "no-store" });
    expect(fetch.mock.calls[0][1].next).toBeUndefined();
  });

  it("falls back to the live page when the link is no longer good", async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(answer(401, { detail: "This preview link has expired." }))
      .mockResolvedValueOnce(answer(200, { page: {}, blocks: [] }));
    vi.stubGlobal("fetch", fetch);
    const result = await composePage("/draft-b", {}, "tok-b");
    expect(result).toMatchObject({ found: true, previewEnded: true });
    expect(fetch.mock.calls[1][0]).toBe(`${API}/api/compose?path=%2Fdraft-b`);
  });
});

describe("/preview", () => {
  it("checks the token, keeps it in a private cookie and opens the page", async () => {
    const fetch = vi.fn().mockResolvedValue(answer(200, { ok: true, expires: 4102444800, at: null }));
    vi.stubGlobal("fetch", fetch);
    const res = await open(new NextRequest(`https://www.natyasutra.test/preview?path=%2Fmudra%2Fpataka&token=${TOKEN}`));
    expect(fetch.mock.calls[0][0]).toBe(`${API}/api/preview?token=${encodeURIComponent(TOKEN)}`);
    expect(res.status).toBe(303);
    expect(res.headers.get("location")).toBe("/mudra/pataka");
    expect(res.headers.get("cache-control")).toBe("private, no-store");
    const cookie = res.cookies.get(PREVIEW_COOKIE)!;
    expect(cookie.value).toBe(TOKEN);
    expect(cookie).toMatchObject({ httpOnly: true, secure: true, sameSite: "lax", path: "/" });
    expect(res.headers.get("set-cookie")).toMatch(/Expires=Fri, 01 Jan 2100/);
  });

  it("refuses a bad link, says why, and leaves preview off", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(answer(401, { detail: "This preview link has expired." })));
    const res = await open(new NextRequest("https://www.natyasutra.test/preview?path=https://evil.test&token=x"));
    expect(res.status).toBe(401);
    expect(res.cookies.get(PREVIEW_COOKIE)).toBeUndefined();
    const html = await res.text();
    expect(html).toContain("This preview link has expired.");
    expect(html).toContain('href="/"');                    // never another site
    expect(res.headers.get("x-robots-tag")).toBe("noindex, nofollow");
  });

  it("says so when the API can't be reached", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("down")));
    const res = await open(new NextRequest(`https://www.natyasutra.test/preview?path=/&token=${TOKEN}`));
    expect(res.status).toBe(401);
    expect(await res.text()).toContain("could not check the preview link");
  });
});

describe("/preview/exit", () => {
  it("turns preview off and goes back to the live page", () => {
    const res = exit(new NextRequest("https://www.natyasutra.test/preview/exit?path=%2Fabout"));
    expect(res.status).toBe(303);
    expect(res.headers.get("location")).toBe("/about");
    expect(res.headers.get("set-cookie")).toMatch(new RegExp(`${PREVIEW_COOKIE}=;.*Expires=Thu, 01 Jan 1970`));
  });
});

describe("the preview bar", () => {
  it("says what is shown and how to leave", () => {
    const html = renderToStaticMarkup(<PreviewBar address="/mudra/pataka" at="2027-01-01T09:00" ended={false} />);
    expect(html).toContain("Drafts and pages that are switched off are shown");
    expect(html).toContain("1 Jan 2027, 9:00 am");
    expect(html).toContain('href="/preview/exit?path=%2Fmudra%2Fpataka"');
  });

  it("says when the link has expired", () => {
    expect(renderToStaticMarkup(<PreviewBar address="/" at={null} ended />)).toContain("Your preview link has expired");
  });
});
