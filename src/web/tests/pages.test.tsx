import { render, screen, within } from "@testing-library/react";
import { ComposedPage } from "@/components/blocks/ComposedPage";
import { FIXTURES, fixture } from "./fixtures";

/** Every page the API composes for the demo site (src/api/tests/test_web_fixtures.py). */
function page(name: string) {
  const data = fixture(name);
  const view = render(<ComposedPage data={data} />);
  const block = (slug: string, n = 0) => view.container.querySelectorAll<HTMLElement>(`[data-block=${slug}]`)[n];
  return { data, ...view, block };
}

describe.each(FIXTURES)("the %s page", (name) => {
  it("renders every block it was sent, each with something in it", () => {
    const { data, container } = page(name);
    const rendered = [...container.querySelectorAll<HTMLElement>("[data-block]")];
    expect(rendered.map((e) => e.dataset.block)).toEqual(data.blocks.map((b) => b.block_slug));
    expect(container.querySelector("[data-unknown-block]")).toBeNull();
    // Only a rating summary with no ratings yet may show nothing.
    const unrated = data.blocks.filter((b) => b.block_slug === "rating_summary"
      && (b.slots.rated as { rating: unknown } | undefined)?.rating == null).map((b) => String(b.placement_id));
    expect(rendered.filter((e) => e.textContent?.trim() === "" && !unrated.includes(e.dataset.placement!))
      .map((e) => e.dataset.block)).toEqual([]);
  });

  it("has exactly one h1, and headings that don't skip a level", () => {
    const { container } = page(name);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    const levels = [...container.querySelectorAll("h1, h2, h3, h4")].map((h) => Number(h.tagName[1]));
    levels.forEach((level, i) => { if (i > 0) expect(level - levels[i - 1]).toBeLessThanOrEqual(1); });
  });

  it("links only to addresses on the site or https", () => {
    const { container } = page(name);
    for (const a of container.querySelectorAll("a")) {
      expect(a.getAttribute("href")).toMatch(/^(\/|https:\/\/|mailto:|tel:|#)/);
    }
  });
});

describe("pages in detail", () => {
  it("guru: the full profile, the guru's classes and a link to them all", () => {
    const { block } = page("guru");
    const profile = block("guru_profile");
    expect(within(profile).getByRole("heading", { level: 2 })).toHaveTextContent("Leela Samson");
    expect(profile.querySelector("img")?.className).toMatch(/aspect-square/);
    expect(within(profile).getByRole("link", { name: /Classes with Leela Samson/ }))
      .toHaveAttribute("href", "/dance-classes?contributor=1");
  });

  it("dance form: its classes, its gurus as portraits, and the other forms", () => {
    const { block } = page("dance-form");
    expect(block("class_grid", 1).querySelector(".rounded-full img")).not.toBeNull();
    expect(within(block("dance_form_explorer")).getByRole("link", { name: /Kathak/ })).toHaveAttribute("href", "/art-forms/kathak");
  });

  it("album: its tracks and the price", () => {
    const { block } = page("album");
    expect(block("curriculum")).toHaveTextContent("2 tracks");
    expect(block("enrol_panel")).toHaveTextContent("₹499");
  });

  it("collection: the classes in it", () => {
    expect(page("collection").block("curriculum")).toHaveTextContent("2 classes");
  });

  it("gallery: every picture with its caption", () => {
    const figures = page("gallery").block("media_gallery").querySelectorAll("figure");
    expect(figures).toHaveLength(3);
    expect(figures[0]).toHaveTextContent("On stage, evening 1");
  });

  it("article: the body with its own headings, below the hero's h1", () => {
    const body = page("article").block("rich_text");
    expect(within(body).getByRole("heading", { name: "Practice" })).toBeInTheDocument();
  });

  it("product: the price and the button to add it to the cart", () => {
    const { data, block } = page("product");
    const panel = block("enrol_panel");
    expect(panel).toHaveTextContent("₹1,200");
    expect(within(panel).getByRole("link", { name: "Add to cart" })).toHaveAttribute("href", `/cart?add=${data.page.subject!.id}`);
  });

  it("video: the video plays from youtube-nocookie, with its guru", () => {
    const { block } = page("video");
    expect(block("video_feature").querySelector("iframe")?.src).toMatch(/^https:\/\/www\.youtube-nocookie\.com\/embed\//);
    expect(block("guru_profile")).toHaveTextContent("Leela Samson");
  });

  it("mudras: the cards say what each mudra means", () => {
    expect(page("mudra-group").block("class_grid")).toHaveTextContent("Flag");
    expect(page("mudras").block("class_grid").querySelectorAll("[data-subject=mudra_group]")).toHaveLength(2);
  });

  it("contact: the email and phone are links", () => {
    const { block } = page("contact");
    const body = block("rich_text");
    expect(body.querySelector("a[href^='mailto:']")).not.toBeNull();
    expect(body.querySelector("a[href^='tel:+91']")).not.toBeNull();
  });

  it("search: the words searched for are in the box, and gurus are ordinary cards among the results", () => {
    const { block } = page("search");
    const listing = block("listing");
    expect(within(listing).getByRole("searchbox")).toHaveValue("adavu");
    expect(listing.querySelectorAll("[data-subject]").length).toBe(7);
  });

  it.each(["dance-classes", "beyond-dance", "workshops", "free", "music", "gurus", "shop", "latest", "photo-gallery",
    "video-gallery"])("%s: the listing shows its results", (name) => {
    const { data, block } = page(name);
    const listing = data.blocks.find((b) => b.block_slug === "listing")!;
    const results = listing.slots[listing.listing?.slot ?? "results"] as unknown[];
    expect(block("listing").querySelectorAll("[data-subject]")).toHaveLength(results.length);
  });

  it("about: a student's story", () => {
    expect(page("about").block("student_story").querySelector("blockquote")).not.toBeNull();
  });
});
