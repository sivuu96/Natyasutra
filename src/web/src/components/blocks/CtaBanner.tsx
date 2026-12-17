import { Button } from "@/components/ui/Button";
import { Picture } from "@/components/ui/Picture";
import { cta, media, text } from "@/lib/slots";
import type { BlockProps } from "./types";

/** cta_banner: one invitation and its buttons, on purple (or on its picture). */
export function CtaBanner({ block }: BlockProps) {
  const primary = cta(block, "cta");
  const secondary = cta(block, "cta_secondary");
  const picture = media(block, "background_image");
  return (
    <section className="container-site py-12">
      <div className="relative isolate overflow-hidden rounded-(--radius-card) bg-gradient-to-br from-brand-purple to-brand-purple-light px-8 py-14 text-center md:px-16">
        {picture && (
          <div className="absolute inset-0 -z-10 opacity-25">
            <Picture media={picture} alt="" className="size-full object-cover" />
          </div>
        )}
        <h2 className="mx-auto max-w-3xl text-3xl font-bold text-white md:text-4xl">{text(block, "headline")}</h2>
        {text(block, "subheadline") && <p className="mx-auto mt-4 max-w-2xl text-lg text-white/80">{text(block, "subheadline")}</p>}
        <div className="mt-8 flex flex-wrap justify-center gap-4">
          {primary && <Button cta={primary} onDark />}
          {secondary && <Button cta={secondary} onDark />}
        </div>
      </div>
    </section>
  );
}
