import { Button } from "@/components/ui/Button";
import { CardGrid, CardRow } from "@/components/ui/CardView";
import { Section } from "@/components/ui/Section";
import { cards, cta, isVariant, title } from "@/lib/slots";
import type { BlockProps } from "./types";

/** class_grid and dance_form_explorer: cards in a grid (or a sideways row with the carousel variant), with a
 * "view all" link. The cards can be of any subject. */
export function CardGridBlock({ block }: BlockProps) {
  const items = cards(block, "items");
  if (items.length === 0) return null;
  const viewAll = cta(block, "view_all");
  const heading = title(block);
  const id = `b${block.placement_id}`;
  return (
    <Section title={heading} id={id}>
      {isVariant(block, "carousel") ? <CardRow cards={items} /> : <CardGrid cards={items} />}
      {viewAll && <div className="mt-8 text-center"><Button cta={viewAll} /></div>}
    </Section>
  );
}

/** recommendation: suggested cards in a sideways row (the carousel layout). */
export function Recommendation({ block }: BlockProps) {
  const items = cards(block, "items");
  if (items.length === 0) return null;
  return (
    <Section title={title(block)} id={`b${block.placement_id}`}>
      <CardRow cards={items} />
    </Section>
  );
}
