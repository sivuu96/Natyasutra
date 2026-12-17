import { Picture } from "@/components/ui/Picture";
import { RichText } from "@/components/ui/RichText";
import { Section } from "@/components/ui/Section";
import { media, text, title } from "@/lib/slots";
import type { BlockProps } from "./types";

/** class_overview: what you will learn, who it is for and what is included. */
export function ClassOverview({ block }: BlockProps) {
  const parts = [
    ["What you will learn", text(block, "what_you_learn")],
    ["Who it is for", text(block, "who_its_for")],
    ["What is included", text(block, "includes")],
  ].filter((p): p is [string, string] => Boolean(p[1]));
  if (parts.length === 0) return null;
  const picture = media(block, "media");
  return (
    <Section title={title(block) ?? "About this class"} id={`b${block.placement_id}`}>
      <div className={`grid gap-10 ${picture ? "lg:grid-cols-[3fr_2fr]" : ""}`}>
        <div className="space-y-8">
          {parts.map(([label, value]) => (
            <div key={label}>
              <h3 className="text-xl font-semibold text-brand-purple">{label}</h3>
              <RichText value={value} className="mt-3" />
            </div>
          ))}
        </div>
        {picture && <Picture media={picture} alt="" className="w-full rounded-(--radius-card) object-cover" />}
      </div>
    </Section>
  );
}
