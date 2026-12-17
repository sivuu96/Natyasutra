import type { Media } from "@/lib/contract.gen";

/** A picture from the API. The pictures are already web sizes on the media CDN, so a plain <img>. ``priority`` is
 * for the first picture on the page (the hero). */
export function Picture({ media, alt, className = "", priority = false }:
  { media: Media | null | undefined; alt?: string; className?: string; priority?: boolean }) {
  if (!media || media.type !== "image") return null;
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={media.url} alt={media.alt ?? alt ?? ""} className={className}
      loading={priority ? "eager" : "lazy"} fetchPriority={priority ? "high" : undefined} decoding="async" />
  );
}

/** The embeddable address of a hosted video (YouTube, Vimeo), or undefined for a plain video file. */
export function embedUrl(url: string): string | undefined {
  const yt = url.match(/^https:\/\/(?:www\.)?(?:youtube\.com\/watch\?v=|youtu\.be\/)([\w-]{6,})/);
  if (yt) return `https://www.youtube-nocookie.com/embed/${yt[1]}`;
  const vimeo = url.match(/^https:\/\/(?:www\.)?vimeo\.com\/(\d+)/);
  if (vimeo) return `https://player.vimeo.com/video/${vimeo[1]}`;
  return undefined;
}

export function Video({ media, title }: { media: Media; title: string }) {
  if (media.type === "image") return <Picture media={media} alt={title} className="size-full object-cover" />;
  const embed = embedUrl(media.url);
  if (embed) {
    return (
      <iframe src={embed} title={title} className="size-full" loading="lazy"
        allow="accelerometer; encrypted-media; gyroscope; picture-in-picture; fullscreen" allowFullScreen />
    );
  }
  return <video src={media.url} controls preload="metadata" className="size-full bg-black" aria-label={title} />;
}
