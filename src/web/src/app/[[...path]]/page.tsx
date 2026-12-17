import type { Metadata } from "next";
import { notFound, permanentRedirect } from "next/navigation";
import { ComposedPage } from "@/components/blocks/ComposedPage";
import { composePage, forwardedParams, toAddress, type SearchParams } from "@/lib/api";
import { jsonLd, jsonLdText, pageMetadata, redirectTarget } from "@/lib/seo";

/** Every page of the site: the address goes to the site API (GET /api/compose), which says which template it is
 * and what to show; ComposedPage renders it. Pages the API doesn't know are 404s, and a page asked for by another
 * address (a guru by id alone, a slug in capitals) is a permanent redirect to its canonical_path. */
type Props = { params: Promise<{ path?: string[] }>; searchParams: Promise<SearchParams> };

async function load({ params, searchParams }: Props) {
  const [{ path }, sp] = await Promise.all([params, searchParams]);
  const address = toAddress(path);
  return { address, query: forwardedParams(sp), result: await composePage(address, sp) };   // cached: one call
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  // Not notFound() here: thrown from the metadata it gives an empty error shell instead of the 404 page.
  const { query, result } = await load(props);
  if (!result.found) return { title: "Page not found", robots: { index: false, follow: false } };
  return pageMetadata(result.page.page, query);
}

export default async function Page(props: Props) {
  const { address, query, result } = await load(props);
  if (!result.found) notFound();
  const data = result.page;
  const target = redirectTarget(address, data.page.canonical_path, query);
  if (target) permanentRedirect(target);
  const ld = jsonLd(data.page);
  return (
    <>
      {ld && <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLdText(ld) }} />}
      <ComposedPage data={data} />
    </>
  );
}
