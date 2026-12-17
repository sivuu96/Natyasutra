import type { Block, ComposeResponse } from "@/lib/contract.gen";
import { title } from "@/lib/slots";
import { BlockView } from "./registry";

/** The blocks of one zone in a row. The API sends blocks in zone order, so a zone is a run of blocks. */
export function zones(blocks: Block[]): { zone: string; blocks: Block[] }[] {
  const out: { zone: string; blocks: Block[] }[] = [];
  for (const b of blocks) {
    const last = out[out.length - 1];
    if (last && last.zone === b.zone) last.blocks.push(b);
    else out.push({ zone: b.zone, blocks: [b] });
  }
  return out;
}

/** Any composed page: its zones, each with its blocks. Pages without a block that gives an h1 (a hero, an event
 * or a body) get the page's title as a hidden h1, so every page has one. */
export function ComposedPage({ data }: { data: ComposeResponse }) {
  const { page, blocks } = data;
  const first = blocks[0];
  const hasH1 = first !== undefined && (["hero", "event_feature"].includes(first.block_slug)
    || (first.block_slug === "rich_text" && Boolean(title(first))));
  return (
    <div data-template={page.template}>
      {!hasH1 && <h1 className="sr-only">{page.title}</h1>}
      {zones(blocks).map((z) => (
        <div key={`${z.zone}-${z.blocks[0].placement_id}`} data-zone={z.zone} className={`zone zone-${z.zone}`}>
          {z.blocks.map((b) => <BlockView key={b.placement_id} block={b} page={page} first={b === first} />)}
        </div>
      ))}
    </div>
  );
}
