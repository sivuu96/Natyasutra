import { Picture, Video } from "@/components/ui/Picture";
import { Section } from "@/components/ui/Section";
import { galleryMedia, title } from "@/lib/slots";
import type { BlockProps } from "./types";

/** media_gallery: a gallery's photos and videos, with their captions. */
export function MediaGallery({ block }: BlockProps) {
  const items = galleryMedia(block, "media");
  if (items.length === 0) return null;
  return (
    <Section title={title(block)} id={`b${block.placement_id}`}>
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {items.map((g) => (
          <li key={g.id}>
            <figure>
              <div className="aspect-[4/3] overflow-hidden rounded-xl bg-soft">
                {g.media.type === "video" ? <Video media={g.media} title={g.title} />
                  : <Picture media={g.media} alt={g.title} className="size-full object-cover" />}
              </div>
              <figcaption className="mt-2 text-sm"><span className="font-semibold">{g.title}</span>
                {g.caption && <span className="block text-ink-muted">{g.caption}</span>}</figcaption>
            </figure>
          </li>
        ))}
      </ul>
    </Section>
  );
}
