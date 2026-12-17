import { Button } from "@/components/ui/Button";
import { Picture, Video } from "@/components/ui/Picture";
import { cta, media, text } from "@/lib/slots";
import type { BlockProps } from "./types";

/** hero: a headline over a picture, with one or two buttons. The page's h1. */
export function Hero({ block, first }: BlockProps) {
  const headline = text(block, "headline");
  const picture = media(block, "media");
  const primary = cta(block, "cta_primary");
  const secondary = cta(block, "cta_secondary");
  return (
    <section className="relative isolate overflow-hidden bg-brand-purple">
      {picture && (
        <div className="absolute inset-0 -z-10">
          {picture.type === "video" ? <Video media={picture} title={headline ?? ""} />
            : <Picture media={picture} alt="" className="size-full object-cover" priority={first} />}
          <div className="absolute inset-0 bg-gradient-to-b from-brand-purple/70 to-brand-purple/90" />
        </div>
      )}
      <div className="container-site flex min-h-[26rem] flex-col justify-center py-20 md:min-h-[32rem]">
        <h1 className="max-w-3xl text-4xl font-bold leading-tight text-white md:text-6xl">{headline}</h1>
        {text(block, "subheadline") && <p className="mt-5 max-w-2xl text-lg text-white/85 md:text-xl">{text(block, "subheadline")}</p>}
        {(primary || secondary) && (
          <div className="mt-9 flex flex-wrap items-center gap-4">
            {primary && <Button cta={primary} onDark />}
            {secondary && <Button cta={secondary} onDark />}
          </div>
        )}
      </div>
    </section>
  );
}
