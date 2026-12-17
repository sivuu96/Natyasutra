import Link from "next/link";
import { Button } from "@/components/ui/Button";
import { Picture } from "@/components/ui/Picture";
import { RichText } from "@/components/ui/RichText";
import { cta, isVariant, media, text } from "@/lib/slots";
import type { BlockProps } from "./types";

/** guru_profile: who teaches. The full variant (the guru's own page) has a large photo and the biography; the
 * compact one (on a class page) is a short card that links to the guru. */
export function GuruProfile({ block }: BlockProps) {
  const photo = media(block, "photo");
  const name = text(block, "name");
  const forms = text(block, "dance_form");
  const bio = text(block, "bio_short");
  const link = cta(block, "classes_link");
  const heading = block.heading?.trim();
  if (isVariant(block, "compact")) {
    return (
      <section className="container-site py-10">
        {heading && <h2 className="mb-5 text-2xl font-bold">{heading}</h2>}
        <div className="flex flex-col gap-6 rounded-(--radius-card) border border-line bg-white p-6 shadow-(--shadow-card) sm:flex-row sm:items-center">
          <Picture media={photo} alt={name} className="size-28 shrink-0 rounded-full object-cover" />
          <div>
            <p className="text-sm font-semibold uppercase tracking-wider text-brand-pink">Your guru</p>
            <h3 className="mt-1 text-2xl font-bold">
              {link ? <Link href={link.url} className="hover:text-brand-pink">{name}</Link> : name}
            </h3>
            {forms && <p className="text-ink-muted">{forms}</p>}
            {bio && <RichText value={bio} className="mt-3" />}
            {link && <div className="mt-3"><Button cta={link} /></div>}
          </div>
        </div>
      </section>
    );
  }
  return (
    <section className="container-site grid gap-10 py-14 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] md:items-start">
      <Picture media={photo} alt={name} className="aspect-square w-full rounded-(--radius-card) object-cover shadow-(--shadow-card)" />
      <div>
        {heading && <p className="text-sm font-semibold uppercase tracking-wider text-brand-pink">{heading}</p>}
        <h2 className="mt-1 text-3xl font-bold md:text-4xl">{name}</h2>
        {forms && <p className="mt-2 text-lg text-ink-muted">{forms}</p>}
        {bio && <RichText value={bio} className="mt-6 text-lg" />}
        {link && <div className="mt-8"><Button cta={link} /></div>}
      </div>
    </section>
  );
}
