import { Stars } from "@/components/ui/Stars";
import { card } from "@/lib/slots";
import type { BlockProps } from "./types";

/** rating_summary: the average rating and how many rated. Nothing until someone has. */
export function RatingSummary({ block }: BlockProps) {
  const rating = card(block, "rated")?.rating;
  if (!rating || rating.count === 0) return null;
  return (
    <section className="container-site py-6">
      <div className="flex items-center gap-4">
        <span className="font-display text-5xl font-bold text-brand-purple">{rating.average.toFixed(1)}</span>
        <div>
          <Stars value={rating.average} />
          <p className="text-sm text-ink-muted">{rating.count} {rating.count === 1 ? "rating" : "ratings"}</p>
        </div>
      </div>
    </section>
  );
}
