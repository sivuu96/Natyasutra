import { Section } from "@/components/ui/Section";
import { duration } from "@/lib/format";
import { parts, title } from "@/lib/slots";
import type { BlockProps } from "./types";

const NOUNS: Record<string, [string, string]> = {
  class: ["lesson", "lessons"], album: ["track", "tracks"], collection: ["class", "classes"],
};

/** curriculum: the class's lessons in order, with their length, and which can be watched free. */
export function Curriculum({ block, page }: BlockProps) {
  const items = [...parts(block, "parts")].sort((a, b) => a.position - b.position);
  if (items.length === 0) return null;
  const total = items.reduce((s, p) => s + (p.duration_s ?? 0), 0);
  const [one, many] = NOUNS[page.template] ?? ["part", "parts"];
  return (
    <Section title={title(block) ?? "Contents"} id={`b${block.placement_id}`}
      intro={`${items.length} ${items.length === 1 ? one : many}${total ? ` · ${duration(total)}` : ""}`}>
      <ol className="divide-y divide-line overflow-hidden rounded-(--radius-card) border border-line bg-white">
        {items.map((p, i) => (
          <li key={p.id} className="flex gap-4 p-5">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-brand-pink-soft font-semibold text-brand-pink-dark">{i + 1}</span>
            <div className="flex-1">
              <p className="font-semibold">
                {p.title}
                {p.is_preview && <span className="ml-2 rounded-full bg-brand-gold/15 px-2 py-0.5 text-xs font-semibold text-brand-gold-text">Free preview</span>}
              </p>
              {p.summary && <p className="mt-1 text-ink-muted">{p.summary}</p>}
            </div>
            {p.duration_s ? <span className="shrink-0 text-sm text-ink-muted">{duration(p.duration_s)}</span> : null}
          </li>
        ))}
      </ol>
    </Section>
  );
}
