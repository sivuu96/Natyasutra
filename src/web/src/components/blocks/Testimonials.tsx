import Link from "next/link";
import { Section } from "@/components/ui/Section";
import { Stars } from "@/components/ui/Stars";
import { date } from "@/lib/format";
import { testimonials, text, title } from "@/lib/slots";
import type { Testimonial } from "@/lib/contract.gen";
import type { BlockProps } from "./types";

export function Quote({ t, large = false }: { t: Testimonial; large?: boolean }) {
  return (
    <figure className="flex h-full flex-col rounded-(--radius-card) border border-line bg-white p-6 shadow-(--shadow-card)" data-testimonial={t.id}>
      <Stars value={t.rating} />
      <blockquote className={`mt-4 flex-1 ${large ? "text-xl" : ""}`}>
        <p className="whitespace-pre-line">{t.text}</p>
      </blockquote>
      <figcaption className="mt-5 text-sm">
        <span className="font-semibold">{t.author}</span>
        {t.about && (
          <> on {t.about_url ? <Link href={t.about_url} className="text-brand-pink hover:underline">{t.about}</Link> : t.about}</>
        )}
        <span className="block text-ink-muted">{date(t.written_on)}</span>
      </figcaption>
    </figure>
  );
}

/** testimonial: what learners say, as quote cards. */
export function Testimonials({ block }: BlockProps) {
  const items = testimonials(block, "items");
  if (items.length === 0) return null;
  return (
    <Section title={title(block) ?? "What learners say"} id={`b${block.placement_id}`} className="bg-soft">
      <ul className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
        {items.map((t) => <li key={t.id}><Quote t={t} /></li>)}
      </ul>
    </Section>
  );
}

/** student_story: one learner's story, large. */
export function StudentStory({ block }: BlockProps) {
  const story = testimonials(block, "story")[0];
  if (!story) return null;
  return (
    <Section title={title(block) ?? text(block, "title")} id={`b${block.placement_id}`}>
      <div className="max-w-3xl"><Quote t={story} large /></div>
    </Section>
  );
}
