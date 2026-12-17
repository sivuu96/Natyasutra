import { readFileSync } from "node:fs";
import { join } from "node:path";
import { render, screen, within } from "@testing-library/react";
import { ComposedPage, zones } from "@/components/blocks/ComposedPage";
import { BLOCKS, BlockView } from "@/components/blocks/registry";
import type { Block } from "@/lib/contract.gen";
import { blockOf, fixture } from "./fixtures";

const home = fixture("home");
const klass = fixture("class");
const listing = fixture("dance-classes");

function renderBlock(page: ReturnType<typeof fixture>, slug: string, n = 0, first = false) {
  return render(<BlockView block={blockOf(page, slug, n)} page={page.page} first={first} />);
}

describe("the registry", () => {
  it("has a component for every block in the composer seed", () => {
    const ddl = join(__dirname, "../../db/ddl");
    const slugs = ["000_11_seed.sql", "058_page_composer.sql"].flatMap((file) => {
      const sql = readFileSync(join(ddl, file), "utf-8");
      return [...sql.matchAll(/INSERT INTO cms_block \(id, slug[^)]*\) VALUES([\s\S]*?);/g)]
        .flatMap((t) => [...t[1].matchAll(/^\s*\(\d+, '(\w+)'/gm)].map((m) => m[1]));
    });
    expect(slugs.length).toBeGreaterThan(15);
    expect(slugs.filter((s) => !(s in BLOCKS))).toEqual([]);
  });

  it("marks a block it doesn't know while developing, and shows nothing for it to visitors", () => {
    const strange: Block = { ...blockOf(home, "story"), block_slug: "spinning_wheel" };
    const { container, unmount } = render(<BlockView block={strange} page={home.page} first={false} />);
    expect(container.querySelector("[data-unknown-block=spinning_wheel]")).toBeInTheDocument();
    unmount();
    vi.stubEnv("NODE_ENV", "production");
    try {
      const again = render(<BlockView block={strange} page={home.page} first={false} />);
      expect(again.container.querySelector("[data-unknown-block]")).toBeNull();
      expect(again.container.textContent).toBe("");
    } finally {
      vi.unstubAllEnvs();
    }
  });
});

describe("the home page", () => {
  it("renders every block the API sent, in its zones and order", () => {
    const { container } = render(<ComposedPage data={home} />);
    const rendered = [...container.querySelectorAll("[data-block]")].map((e) => e.getAttribute("data-block"));
    expect(rendered).toEqual(home.blocks.map((b) => b.block_slug));
    const zoneNames = [...container.querySelectorAll("div[data-zone].zone")].map((e) => e.getAttribute("data-zone"));
    expect(zoneNames).toEqual(zones(home.blocks).map((z) => z.zone));
    expect(new Set(zoneNames).size).toBe(zoneNames.length);
  });

  it("has one h1, the hero's headline, and its buttons", () => {
    const { container } = render(<ComposedPage data={home} />);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Discover the beauty of Indian classical dance");
    const hero = blockOf(home, "hero");
    const primary = hero.slots.cta_primary as { label: string; url: string };
    const heroEl = container.querySelector("[data-block=hero]") as HTMLElement;
    expect(within(heroEl).getByRole("link", { name: primary.label })).toHaveAttribute("href", primary.url);
  });

  it("loads the hero picture first and the others lazily", () => {
    const { container } = render(<ComposedPage data={home} />);
    const imgs = [...container.querySelectorAll("img")];
    expect(imgs[0]).toHaveAttribute("loading", "eager");
    expect(imgs[0].getAttribute("src")).toMatch(/^https:\/\/media\.test\//);
    expect(imgs.slice(1).every((i) => i.getAttribute("loading") === "lazy")).toBe(true);
  });

  it("shows the dance forms and classes as cards that link to their pages", () => {
    renderBlock(home, "class_grid", 1);
    const section = screen.getByRole("region", { name: "Featured dance classes" });
    const links = within(section).getAllByRole("link");
    expect(links.map((a) => a.getAttribute("href"))).toEqual(expect.arrayContaining(["/classes/adavus", "/dance-classes"]));
    expect(section).toHaveTextContent("with Leela Samson");
    expect(section).toHaveTextContent("₹2,499");
    expect(section).toHaveTextContent("Free");
  });

  it("shows the gurus' grid as a sideways row in the carousel variant", () => {
    const { container } = renderBlock(home, "class_grid", 0);
    expect(container.querySelector("ul.snap-x")).toBeInTheDocument();
    expect(container).toHaveTextContent("Leela Samson");
  });

  it("features the next workshop with its date and time", () => {
    renderBlock(home, "event_feature");
    const event = screen.getByRole("link", { name: /Abhinaya Weekend/ });
    expect(event).toHaveTextContent("9 Jan 2027, 6:30 pm");
    expect(event).toHaveTextContent("₹1,500");
  });

  it("shows testimonials with the author's short name and the stars", () => {
    renderBlock(home, "testimonial");
    expect(screen.getAllByRole("img", { name: /Rated [\d.]+ out of 5/ }).length).toBe(3);
    expect(screen.getAllByText("Asha R.").length).toBe(3);
  });
});

describe("a class page", () => {
  it("renders every block, with the class's title as its h1", () => {
    const { container } = render(<ComposedPage data={klass} />);
    expect([...container.querySelectorAll("[data-block]")].map((e) => e.getAttribute("data-block")))
      .toEqual(klass.blocks.map((b) => b.block_slug));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Adavus");
  });

  it("shows what you learn as the admin's lists", () => {
    const { container } = renderBlock(klass, "class_overview");
    expect(screen.getByRole("heading", { name: "What you will learn" })).toBeInTheDocument();
    expect(container.querySelectorAll("li").length).toBe(5);
    expect(container).toHaveTextContent("Complete beginners");
  });

  it("lists the lessons in order, with their length and the free preview", () => {
    renderBlock(klass, "curriculum");
    const items = screen.getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual([
      expect.stringContaining("Namaskaram"), expect.stringContaining("Tatta adavu"),
      expect.stringContaining("Natta adavu"), expect.stringContaining("Visharu adavu")]);
    expect(items[0]).toHaveTextContent("Free preview");
    expect(items[0]).toHaveTextContent("9 min");
    expect(items[1]).not.toHaveTextContent("Free preview");
    expect(screen.getByText(/4 lessons · 1 h 18 min/)).toBeInTheDocument();
  });

  it("plays the trailer from youtube-nocookie", () => {
    const { container } = renderBlock(klass, "video_feature");
    expect(container.querySelector("iframe")?.getAttribute("src")).toBe("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ");
  });

  it("introduces the guru in the compact card, linking to the guru's page", () => {
    renderBlock(klass, "guru_profile");
    expect(screen.getByText("Your guru")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "Leela Samson" });
    expect(link.getAttribute("href")).toMatch(/^\/gurus\/\d+-leela-samson$/);
  });

  it("sums up the rating", () => {
    renderBlock(klass, "rating_summary");
    expect(screen.getByText("4.5")).toBeInTheDocument();
    expect(screen.getByText("2 ratings")).toBeInTheDocument();
  });

  it("offers to enrol at the class's price", () => {
    const { container } = renderBlock(klass, "enrol_panel");
    expect(container.querySelector("[data-price]")).toHaveTextContent("₹2,499");
    const offer = blockOf(klass, "enrol_panel").slots.offer as { id: number };
    expect(screen.getByRole("link", { name: "Enrol" })).toHaveAttribute("href", `/cart?add=${offer.id}`);
  });
});

describe("a listing", () => {
  it("shows the facets as links, the count and the results", () => {
    const { container } = renderBlock(listing, "listing");
    const b = blockOf(listing, "listing");
    expect(screen.getByText(`${b.listing!.total} results`)).toBeInTheDocument();
    for (const f of b.listing!.facets) {
      const nav = screen.getByRole("navigation", { name: f.label });
      expect(within(nav).getByRole("link", { name: "All" })).toHaveAttribute("aria-current", "true");
      for (const o of f.options) {
        expect(within(nav).getByRole("link", { name: o.label })).toHaveAttribute("href", `/dance-classes?${f.name}=${o.value}`);
      }
    }
    expect(container.querySelectorAll("[data-subject]").length).toBe(b.listing!.total);
  });

  it("says when nothing is found", () => {
    const b = blockOf(listing, "listing");
    const empty: Block = { ...b, slots: { ...b.slots, results: [] }, listing: { ...b.listing!, total: 0 } };
    render(<BlockView block={empty} page={listing.page} first={false} />);
    expect(screen.getByText(/Nothing found/)).toBeInTheDocument();
  });
});

describe("blocks with nothing to show", () => {
  it.each(["class_grid", "testimonial", "recommendation"])("%s renders nothing without items", (slug) => {
    const page = slug === "recommendation" ? klass : home;
    const b = blockOf(page, slug);
    const { container } = render(<BlockView block={{ ...b, slots: { ...b.slots, items: [] } }} page={page.page} first={false} />);
    expect(container.querySelector("section")).toBeNull();
  });
});
