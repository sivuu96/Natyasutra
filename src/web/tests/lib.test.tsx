import { render } from "@testing-library/react";
import { listingHref, listingQuery } from "@/components/blocks/ListingBlock";
import { RichText, clean } from "@/components/ui/RichText";
import { embedUrl } from "@/components/ui/Picture";
import { composeUrl, forwardedParams, toAddress } from "@/lib/api";
import type { Block } from "@/lib/contract.gen";
import { dateTime, duration, price } from "@/lib/format";
import { cards, cta, isVariant, media, text, title } from "@/lib/slots";

const block = (slots: Block["slots"], extra: Partial<Block> = {}): Block => ({
  block_slug: "x", heading: null, layout: "story", listing: null, placement_id: 1, slots, variant: null,
  variant_config: {}, zone: "context", ...extra,
});

describe("slots", () => {
  it("reads each slot as what it holds", () => {
    const b = block({ t: "Hello", blank: "  ", c: { kind: "cta", label: "Go", url: "/", style: "primary" } });
    expect(text(b, "t")).toBe("Hello");
    expect(text(b, "blank")).toBeUndefined();
    expect(cta(b, "c")?.label).toBe("Go");
    expect(media(b, "c")).toBeUndefined();
    expect(cards(b, "c")).toEqual([]);
    expect(cards(b, "missing")).toEqual([]);
  });

  it("prefers the placement's heading to the title slot", () => {
    expect(title(block({ title: "Slot" }))).toBe("Slot");
    expect(title(block({ title: "Slot" }, { heading: "Own" }))).toBe("Own");
  });

  it("knows a variant by its code or its config", () => {
    expect(isVariant(block({}, { block_slug: "class_grid", variant: "class_grid_carousel" }), "carousel")).toBe(true);
    expect(isVariant(block({}, { variant_config: { compact: true } }), "compact")).toBe(true);
    expect(isVariant(block({}), "carousel")).toBe(false);
  });
});

describe("format", () => {
  it("prices in rupees, dollars or free", () => {
    expect(price({ is_free: true, inr: null, usd: null })).toBe("Free");
    expect(price({ is_free: false, inr: 124999, usd: null })).toBe("₹1,24,999");
    expect(price({ is_free: false, inr: null, usd: 30 })).toBe("$30");
    expect(price({ is_free: false, inr: null, usd: 29.5 })).toBe("$29.50");
    expect(price(null)).toBeUndefined();
  });

  it("shows times as written (India time), without moving them", () => {
    expect(dateTime("2027-01-09T18:30:00")).toBe("9 Jan 2027, 6:30 pm");
    expect(dateTime("2027-01-09T00:05:00")).toBe("9 Jan 2027, 12:05 am");
  });

  it("shows lengths", () => {
    expect(duration(40)).toBe("40 s");
    expect(duration(2700)).toBe("45 min");
    expect(duration(3900)).toBe("1 h 5 min");
  });
});

describe("the API client", () => {
  it("turns the route into the address", () => {
    expect(toAddress(undefined)).toBe("/");
    expect(toAddress(["classes", "adavus"])).toBe("/classes/adavus");
    expect(toAddress(["classes", "%E0%A4%A8"])).toBe("/classes/न");
    expect(toAddress(["bad%"])).toBe("/bad%");
  });

  it("forwards the query sorted, first values only, without path or visit", () => {
    expect(forwardedParams({ page: "2", category: ["kathak", "odissi"], path: "/x", visit_id: "v", q: "" }))
      .toEqual([["category", "kathak"], ["page", "2"]]);
    expect(composeUrl("/dance-classes", { cost: "free" })).toBe("http://127.0.0.1:8100/api/compose?path=%2Fdance-classes&cost=free");
  });
});

describe("listing links", () => {
  const listing = { slot: "results", total: 50, page: 2, page_size: 24, search: "abhinaya",
    facets: [{ name: "category", label: "Category", options: [], selected: "kathak" }] };

  it("keep the other filters and go back to page 1 when a filter changes", () => {
    const q = listingQuery(listing);
    expect(q).toEqual({ category: "kathak", q: "abhinaya", page: "2" });
    expect(listingHref("/search", q, { category: "odissi" })).toBe("/search?category=odissi&q=abhinaya");
    expect(listingHref("/search", q, { category: null })).toBe("/search?q=abhinaya");
    expect(listingHref("/search", q, { page: "3" })).toBe("/search?category=kathak&page=3&q=abhinaya");
  });
});

describe("rich text", () => {
  it("keeps the admin's formatting and drops anything that runs", () => {
    const html = clean('<p onclick="x()">Hi <a href="javascript:alert(1)">x</a><a href="https://a.b" target="_blank">ok</a>' +
      '<script>alert(1)</script><img src="http://insecure/x.png"><img src="https://ok/x.png" onerror="y()"></p>');
    expect(html).not.toMatch(/onclick|javascript|script|onerror|http:\/\/insecure/);
    expect(html).toContain('href="https://a.b"');
    expect(html).toMatch(/rel="noopener noreferrer"/);
    expect(html).toContain('src="https://ok/x.png"');
  });

  it("shows plain text as paragraphs", () => {
    const { container } = render(<RichText value={"One.\n\nTwo, 3 < 4."} />);
    expect([...container.querySelectorAll("p")].map((p) => p.textContent)).toEqual(["One.", "Two, 3 < 4."]);
  });
});

describe("videos", () => {
  it("embeds YouTube without cookies and Vimeo in its player", () => {
    expect(embedUrl("https://www.youtube.com/watch?v=dQw4w9WgXcQ")).toBe("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ");
    expect(embedUrl("https://vimeo.com/76979871")).toBe("https://player.vimeo.com/video/76979871");
    expect(embedUrl("https://media.test/a.mp4")).toBeUndefined();
  });
});

describe("the header's current section", () => {
  it("is the section's own page or a page under it", async () => {
    const { isCurrent } = await import("@/components/layout/NavLinks");
    expect(isCurrent("/gurus", "/gurus")).toBe(true);
    expect(isCurrent("/gurus/1-leela-samson", "/gurus")).toBe(true);
    expect(isCurrent("/free/first-steps", "/free")).toBe(true);
    expect(isCurrent("/freedom", "/free")).toBe(false);
    expect(isCurrent("/", "/gurus")).toBe(false);
  });
});
