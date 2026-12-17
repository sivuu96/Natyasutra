import type { Metadata } from "next";
import { notFound, permanentRedirect } from "next/navigation";
import { ComposedPage } from "@/components/blocks/ComposedPage";
import { composePage, forwardedParams, toAddress, type SearchParams } from "@/lib/api";

/** Every page of the site: the address goes to the site API (GET /api/compose), which says which template it is
 * and what to show; ComposedPage renders it. Pages the API doesn't know are 404s. */
type Props = { params: Promise<{ path?: string[] }>; searchParams: Promise<SearchParams> };

async function load({ params, searchParams }: Props) {
  const [{ path }, sp] = await Promise.all([params, searchParams]);
  const address = toAddress(path);
  return { address, sp, result: await composePage(address, sp) };   // one request: composePage is cached
}

export async function generateMetadata(props: Props): Promise<Metadata> {
  // Not notFound() here: thrown from the metadata it gives an empty error shell instead of the 404 page.
  const { result } = await load(props);
  if (!result.found) return { title: "Page not found" };
  const { page } = result.page;
  const description = page.meta_description ?? undefined;
  const image = page.share_image?.type === "image" ? [{ url: page.share_image.url }] : undefined;
  return {
    title: page.meta_title ?? page.title,
    description,
    alternates: { canonical: page.canonical_path },
    openGraph: { title: page.meta_title ?? page.title, description, url: page.canonical_path, images: image },
  };
}

export default async function Page(props: Props) {
  const { address, sp, result } = await load(props);
  if (!result.found) notFound();
  const data = result.page;
  if (data.page.canonical_path !== address) {
    const qs = new URLSearchParams(forwardedParams(sp)).toString();
    permanentRedirect(qs ? `${data.page.canonical_path}?${qs}` : data.page.canonical_path);
  }
  return <ComposedPage data={data} />;
}
