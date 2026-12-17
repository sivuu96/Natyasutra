import { Picture } from "@/components/ui/Picture";
import { RichText } from "@/components/ui/RichText";
import { media, text, title } from "@/lib/slots";
import type { BlockProps } from "./types";

/** rich_text: an article's or page's body. On a page with no hero its title is the page's h1. */
export function RichTextBlock({ block, first }: BlockProps) {
  const body = text(block, "body");
  if (!body) return null;
  const heading = title(block);
  const picture = media(block, "media");
  return (
    <section className="container-site py-12">
      <div className="mx-auto max-w-3xl">
        {heading && (first ? <h1 className="mb-6 text-4xl font-bold">{heading}</h1> : <h2 className="mb-6 text-3xl font-bold">{heading}</h2>)}
        {picture && <Picture media={picture} alt="" className="mb-8 w-full rounded-(--radius-card) object-cover" priority={first} />}
        <RichText value={body} className="text-lg" />
      </div>
    </section>
  );
}
