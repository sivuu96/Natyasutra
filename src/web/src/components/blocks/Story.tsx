import { Picture } from "@/components/ui/Picture";
import { RichText } from "@/components/ui/RichText";
import { media, text } from "@/lib/slots";
import type { BlockProps } from "./types";

/** story: a headline and a few paragraphs, with a picture and a quote if there are. */
export function Story({ block }: BlockProps) {
  const picture = media(block, "media");
  const quote = text(block, "optional_quote");
  const body = text(block, "body_text");
  return (
    <section className="container-site grid gap-10 py-14 md:py-20 lg:grid-cols-2 lg:items-center">
      <div className={picture ? "" : "lg:col-span-2 lg:max-w-3xl"}>
        <h2 className="text-3xl font-bold md:text-4xl">{text(block, "headline")}</h2>
        {body && <RichText value={body} className="mt-6 text-lg" />}
        {quote && (
          <blockquote className="mt-8 border-l-4 border-brand-pink pl-5 font-display text-xl italic text-brand-purple">
            {quote}
          </blockquote>
        )}
      </div>
      {picture && <Picture media={picture} alt="" className="aspect-[4/3] w-full rounded-(--radius-card) object-cover" />}
    </section>
  );
}
