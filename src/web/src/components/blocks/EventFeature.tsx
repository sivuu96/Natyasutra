import { Button } from "@/components/ui/Button";
import { Picture } from "@/components/ui/Picture";
import { dateTime, price } from "@/lib/format";
import { card, cta, media, text } from "@/lib/slots";
import type { BlockProps } from "./types";

/** event_feature: the next workshop or webinar, as a wide banner. Without an event it shows the invitation alone. */
export function EventFeature({ block, first }: BlockProps) {
  const event = card(block, "event");
  const picture = event?.image ?? media(block, "media");
  const button = cta(block, "cta");
  const headline = text(block, "headline");
  return (
    <section className="container-site py-12">
      <div className="relative isolate overflow-hidden rounded-(--radius-card) bg-brand-purple">
        <div className="absolute inset-0 -z-10">
          <Picture media={picture} alt="" className="size-full object-cover opacity-40" priority={first} />
        </div>
        <div className="grid gap-6 p-8 md:grid-cols-[1fr_auto] md:items-end md:p-14">
          <div>
            {text(block, "eyebrow") && <p className="text-sm font-semibold uppercase tracking-wider text-brand-pink-light">{text(block, "eyebrow")}</p>}
            {first ? <h1 className="mt-2 text-3xl font-bold text-white md:text-4xl">{headline}</h1>
              : <h2 className="mt-2 text-3xl font-bold text-white md:text-4xl">{headline}</h2>}
            {text(block, "subheadline") && <p className="mt-3 max-w-xl text-white/80">{text(block, "subheadline")}</p>}
            {event && (
              <a href={event.url} className="mt-6 block max-w-xl rounded-xl bg-white/10 p-5 text-white backdrop-blur hover:bg-white/15" data-subject="event">
                <p className="text-xl font-semibold">{event.title}</p>
                <p className="mt-1 text-white/80">
                  {[dateTime(event.starts_at), event.venue, event.guru && `with ${event.guru}`, price(event.price)].filter(Boolean).join(" · ")}
                </p>
              </a>
            )}
          </div>
          {button && <Button cta={button} onDark />}
        </div>
      </div>
    </section>
  );
}
