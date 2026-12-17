import { Button } from "@/components/ui/Button";
import { RichText } from "@/components/ui/RichText";
import { Video } from "@/components/ui/Picture";
import { cta, media, text, title } from "@/lib/slots";
import type { Media } from "@/lib/contract.gen";
import type { BlockProps } from "./types";

/** video_feature: one video to watch (a class trailer), with its title and words. */
export function VideoFeature({ block }: BlockProps) {
  const raw = block.slots["video_url"];
  const video: Media | undefined = media(block, "video_url")
    ?? (typeof raw === "string" && raw ? { kind: "media", type: "video", url: raw, key: null, alt: null } : undefined);
  if (!video) return null;
  const heading = title(block) ?? "";
  const description = text(block, "description");
  const button = cta(block, "cta");
  return (
    <section className="bg-brand-purple py-14 text-white md:py-20">
      <div className="container-site grid gap-10 lg:grid-cols-[3fr_2fr] lg:items-center">
        <div className="aspect-video overflow-hidden rounded-(--radius-card) bg-black">
          <Video media={video} title={heading} />
        </div>
        <div>
          <h2 className="text-3xl font-bold">{heading}</h2>
          {description && <RichText value={description} className="mt-4 text-white/85" />}
          {button && <div className="mt-6"><Button cta={button} onDark /></div>}
        </div>
      </div>
    </section>
  );
}
