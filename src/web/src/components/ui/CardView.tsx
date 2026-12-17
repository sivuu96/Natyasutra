import Link from "next/link";
import type { Card } from "@/lib/contract.gen";
import { date, dateTime, duration, price } from "@/lib/format";
import { Picture } from "./Picture";
import { Stars } from "./Stars";

const FORMAT_LABEL = { class: "Class", workshop: "Workshop", webinar: "Webinar" } as const;

function Placeholder({ title }: { title: string }) {
  return (
    <div aria-hidden="true" className="flex size-full items-center justify-center bg-brand-pink-soft font-display text-4xl font-bold text-brand-pink/40">
      {title.slice(0, 1)}
    </div>
  );
}

/** A guru: a round photo and the name. */
function GuruCard({ card }: { card: Card }) {
  return (
    <Link href={card.url} className="group flex flex-col items-center text-center" data-subject="guru">
      <div className="size-32 overflow-hidden rounded-full border-4 border-white shadow-(--shadow-card-hover) md:size-40">
        {card.image ? <Picture media={card.image} alt={card.title} className="size-full object-cover transition-transform duration-500 group-hover:scale-105" />
          : <Placeholder title={card.title} />}
      </div>
      <h3 className="mt-4 text-lg font-semibold group-hover:text-brand-pink">{card.title}</h3>
      {card.dance_form && <p className="text-sm text-ink-muted">{card.dance_form}</p>}
    </Link>
  );
}

const onlyGurus = (cards: Card[]) => cards.length > 0 && cards.every((c) => c.subject === "guru");

/** Anything shown as a card. The fields set depend on the subject (contract: Card). A guru is a round portrait
 * among other gurus, and an ordinary card among other things (search results). */
export function CardView({ card, portrait = card.subject === "guru" }: { card: Card; portrait?: boolean }) {
  if (portrait) return <GuruCard card={card} />;
  const cost = price(card.price);
  const meta = [card.dance_form, card.level].filter(Boolean).join(" · ");
  const when = dateTime(card.starts_at);
  const length = duration(card.duration_s);
  return (
    <Link href={card.url} data-subject={card.subject}
      className="group flex h-full flex-col overflow-hidden rounded-(--radius-card) border border-line bg-white shadow-(--shadow-card) transition-all duration-500 hover:-translate-y-1 hover:shadow-(--shadow-card-hover)">
      <div className="relative aspect-[4/3] overflow-hidden bg-soft">
        {card.image ? <Picture media={card.image} alt={card.title} className="size-full object-cover transition-transform duration-500 group-hover:scale-105" />
          : <Placeholder title={card.title} />}
        {card.format && card.format !== "class" && (
          <span className="absolute left-3 top-3 rounded-full bg-brand-purple px-3 py-1 text-xs font-semibold text-white">
            {FORMAT_LABEL[card.format]}
          </span>
        )}
        {length && <span className="absolute bottom-3 right-3 rounded bg-black/70 px-2 py-0.5 text-xs text-white">{length}</span>}
      </div>
      <div className="flex flex-1 flex-col gap-2 p-5">
        {meta && <p className="text-xs font-semibold uppercase tracking-wider text-brand-gold-text">{meta}</p>}
        <h3 className="text-lg font-semibold leading-snug group-hover:text-brand-pink">{card.title}</h3>
        {card.meaning && <p className="text-sm italic text-ink-muted">{card.meaning}</p>}
        {card.guru && <p className="text-sm text-ink-muted">with {card.guru}</p>}
        {card.summary && <p className="line-clamp-2 text-sm text-ink-muted">{card.summary}</p>}
        {when && <p className="text-sm font-medium text-brand-purple">{when}{card.venue ? ` · ${card.venue}` : ""}</p>}
        {card.published_on && <p className="text-sm text-ink-muted">{date(card.published_on)}</p>}
        {card.count != null && <p className="text-sm text-ink-muted">{card.count} {card.subject === "mudra_group" ? "mudras" : "items"}</p>}
        {(cost || card.rating) && (
          <div className="mt-auto flex items-center justify-between pt-3">
            {card.rating ? <span className="flex items-center gap-1 text-sm"><Stars value={card.rating.average} />
              <span className="text-ink-muted">({card.rating.count})</span></span> : <span />}
            {cost && <span className={`font-bold ${card.price?.is_free ? "text-green-700" : "text-brand-purple"}`}>{cost}</span>}
          </div>
        )}
      </div>
    </Link>
  );
}

export function CardGrid({ cards, columns = 3 }: { cards: Card[]; columns?: 3 | 4 }) {
  const guru = onlyGurus(cards);
  const cols = guru ? "grid-cols-2 sm:grid-cols-3 lg:grid-cols-6"
    : columns === 4 ? "sm:grid-cols-2 lg:grid-cols-4" : "sm:grid-cols-2 lg:grid-cols-3";
  return (
    <ul className={`grid gap-6 ${cols}`}>
      {cards.map((c) => <li key={`${c.subject}-${c.id}`}><CardView card={c} portrait={guru} /></li>)}
    </ul>
  );
}

/** Cards in a row that scrolls sideways (the carousel layout). Plain CSS scroll snapping: no script needed. */
export function CardRow({ cards }: { cards: Card[] }) {
  const guru = onlyGurus(cards);
  return (
    <ul className="-mx-4 flex snap-x snap-mandatory gap-6 overflow-x-auto px-4 pb-4 [scrollbar-width:thin]">
      {cards.map((c) => (
        <li key={`${c.subject}-${c.id}`} className={`${guru ? "w-44 md:w-48" : "w-72 md:w-80"} shrink-0 snap-start`}><CardView card={c} portrait={guru} /></li>
      ))}
    </ul>
  );
}
