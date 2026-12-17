import Link from "next/link";
import { CardGrid } from "@/components/ui/CardView";
import { Section } from "@/components/ui/Section";
import { cards, title } from "@/lib/slots";
import type { Listing } from "@/lib/contract.gen";
import type { BlockProps } from "./types";

type Query = Record<string, string>;

/** The listing's current query (filters, search, page), from what the API says it read. */
export function listingQuery(listing: Listing): Query {
  const q: Query = {};
  for (const f of listing.facets) if (f.selected) q[f.name] = f.selected;
  if (listing.search) q.q = listing.search;
  if (listing.page > 1) q.page = String(listing.page);
  return q;
}

/** A link to the same page with ``change`` applied (null removes a parameter). Any change but paging goes back
 * to page 1. */
export function listingHref(path: string, current: Query, change: Record<string, string | null>): string {
  const next: Query = { ...current };
  if (!("page" in change)) delete next.page;
  for (const [k, v] of Object.entries(change)) {
    if (v === null) delete next[k];
    else next[k] = v;
  }
  const qs = new URLSearchParams(Object.entries(next).sort(([a], [b]) => a.localeCompare(b))).toString();
  return qs ? `${path}?${qs}` : path;
}

/** listing: the results of a page's search or filters, with facet chips, a search box on /search, and pages. */
export function ListingBlock({ block, page }: BlockProps) {
  const listing = block.listing;
  const results = cards(block, listing?.slot ?? "results");
  const path = page.canonical_path;
  const heading = title(block);
  if (!listing) {
    return results.length ? <Section title={heading} id={`b${block.placement_id}`}><CardGrid cards={results} /></Section> : null;
  }
  const current = listingQuery(listing);
  const pages = Math.max(1, Math.ceil(listing.total / listing.page_size));
  const isSearch = page.template === "search";
  return (
    <Section title={heading} id={`b${block.placement_id}`}>
      {isSearch && (
        <form action={path} method="get" role="search" className="mb-8 flex max-w-2xl gap-3">
          <label htmlFor="listing-q" className="sr-only">Search</label>
          <input id="listing-q" name="q" type="search" defaultValue={listing.search ?? ""} autoComplete="off"
            placeholder="Classes, gurus, mudras…" className="flex-1 rounded-xl border border-line bg-white px-4 py-3" />
          <button type="submit" className="rounded-(--radius-button) bg-brand-pink px-6 py-3 font-bold text-white hover:bg-brand-pink-dark">Search</button>
        </form>
      )}
      {listing.facets.map((f) => (
        <nav key={f.name} aria-label={f.label} className="mb-4 flex flex-wrap items-center gap-2" data-facet={f.name}>
          <span className="mr-1 text-sm font-semibold text-ink-muted">{f.label}</span>
          <Chip href={listingHref(path, current, { [f.name]: null })} active={!f.selected}>All</Chip>
          {f.options.map((o) => (
            <Chip key={o.value} href={listingHref(path, current, { [f.name]: o.value })} active={f.selected === o.value}>{o.label}</Chip>
          ))}
        </nav>
      ))}
      <p className="mb-6 mt-6 text-sm text-ink-muted" aria-live="polite">
        {listing.total === 0 ? "Nothing found. Try fewer filters." : `${listing.total} ${listing.total === 1 ? "result" : "results"}`}
      </p>
      {results.length > 0 && <CardGrid cards={results} />}
      {pages > 1 && (
        <nav aria-label="Pages" className="mt-10 flex items-center justify-center gap-4">
          {listing.page > 1 && <Link className="font-semibold text-brand-pink" href={listingHref(path, current, { page: listing.page === 2 ? null : String(listing.page - 1) })} rel="prev">← Previous</Link>}
          <span className="text-sm text-ink-muted">Page {listing.page} of {pages}</span>
          {listing.page < pages && <Link className="font-semibold text-brand-pink" href={listingHref(path, current, { page: String(listing.page + 1) })} rel="next">Next →</Link>}
        </nav>
      )}
    </Section>
  );
}

function Chip({ href, active, children }: { href: string; active: boolean; children: React.ReactNode }) {
  return (
    <Link href={href} aria-current={active ? "true" : undefined} scroll={false}
      className={`rounded-full border px-4 py-1.5 text-sm font-medium ${active ? "border-brand-pink bg-brand-pink text-white" : "border-line bg-white hover:border-brand-pink"}`}>
      {children}
    </Link>
  );
}
