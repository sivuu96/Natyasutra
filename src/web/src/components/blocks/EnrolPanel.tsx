import { Button } from "@/components/ui/Button";
import { Stars } from "@/components/ui/Stars";
import { dateTime, price } from "@/lib/format";
import { card, cta, title } from "@/lib/slots";
import type { BlockProps } from "./types";

/** enrol_panel: the price and the button to enrol. A sticky button keeps it in reach on a phone. */
export function EnrolPanel({ block }: BlockProps) {
  const offer = card(block, "offer");
  const button = cta(block, "cta");
  if (!offer || !button) return null;
  const cost = price(offer.price);
  return (
    <section className="container-site py-10" id="enrol">
      <div className="flex flex-col gap-6 rounded-(--radius-card) border-2 border-brand-pink-soft bg-white p-8 shadow-(--shadow-pink) md:flex-row md:items-center md:justify-between">
        <div>
          <h2 className="text-2xl font-bold">{title(block) ?? offer.title}</h2>
          <p className="mt-1 text-ink-muted">
            {[offer.guru && `with ${offer.guru}`, offer.level, dateTime(offer.starts_at), offer.venue].filter(Boolean).join(" · ")}
          </p>
          {offer.rating && <p className="mt-2 flex items-center gap-2 text-sm"><Stars value={offer.rating.average} /> {offer.rating.average.toFixed(1)} ({offer.rating.count})</p>}
        </div>
        <div className="flex flex-col items-start gap-3 md:items-end">
          {cost && <p className={`text-3xl font-bold ${offer.price?.is_free ? "text-green-700" : "text-brand-purple"}`} data-price>{cost}</p>}
          <Button cta={button} />
        </div>
      </div>
    </section>
  );
}
