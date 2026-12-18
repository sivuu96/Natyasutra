import type { Metadata } from "next";
import { cookies } from "next/headers";
import { notFound, permanentRedirect } from "next/navigation";
import { ComposedPage } from "@/components/blocks/ComposedPage";
import { PreviewBar } from "@/components/layout/PreviewBar";
import { VisitorBar } from "@/components/layout/VisitorBar";
import { composePage, fetchVisitorStates, forwardedParams, toAddress, type SearchParams } from "@/lib/api";
import { PREVIEW_COOKIE, previewMoment } from "@/lib/preview";
import { VISITOR_COOKIE, chosenState } from "@/lib/visitor";
import { jsonLd, jsonLdText, pageMetadata, redirectTarget } from "@/lib/seo";

/** Every page of the site: the address goes to the site API (GET /api/compose), which says which template it is
 * and what to show; ComposedPage renders it. Pages the API doesn't know are 404s, and a page asked for by another
 * address (a guru by id alone, a slug in capitals) is a permanent redirect to its canonical_path. */
type Props = { params: Promise<{ path?: string[] }>; searchParams: Promise<SearchParams> };

async function load({ params, searchParams }: Props) {
  const [{ path }, sp, jar] = await Promise.all([params, searchParams, cookies()]);
  const address = toAddress(path);
  const preview = jar.get(PREVIEW_COOKIE)?.value || null;     // set by /preview (lib/preview.ts)
  // Set by /visitor (lib/visitor.ts), and used only while the API offers that state: never on the live site.
  const chosen = jar.get(VISITOR_COOKIE)?.value;
  const states = chosen ? await fetchVisitorStates() : null;
  const visitor = chosenState(states, chosen);
  const result = await composePage(address, sp, preview, visitor?.code);   // cached: one call
  return { address, query: forwardedParams(sp), preview, visitor, states, result };
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  // Not notFound() here: thrown from the metadata it gives an empty error shell instead of the 404 page.
  const { query, preview, visitor, result } = await load(props);
  if (!result.found) return { title: "Page not found", robots: { index: false, follow: false } };
  const meta = pageMetadata(result.page.page, query);
  // A preview or a personalised page is never listed.
  return preview || visitor ? { ...meta, robots: { index: false, follow: false } } : meta;
}

export default async function Page(props: Props) {
  const { address, query, preview, visitor, states, result } = await load(props);
  if (!result.found) notFound();
  const data = result.page;
  const target = redirectTarget(address, data.page.canonical_path, query);
  if (target) permanentRedirect(target);
  const ld = jsonLd(data.page);
  return (
    <>
      {preview && <PreviewBar address={address} at={previewMoment(preview)} ended={!!result.previewEnded} />}
      {visitor && states && <VisitorBar address={address} state={visitor} states={states} intent={data.intent} />}
      {ld && <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLdText(ld) }} />}
      <ComposedPage data={data} />
    </>
  );
}
