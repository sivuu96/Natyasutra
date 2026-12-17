/** Reading a block's slots by what they hold. Each slot value says what it is (``kind``), so a block asks for
 * "the cta in slot cta" and gets it, or undefined when the slot is empty or holds something else. */
import type { Block, Card, Cta, GalleryMedia, Media, Part, Testimonial } from "./contract.gen";

type SlotValue = Block["slots"][string];
type Content = Card | Testimonial | Part | GalleryMedia;

function isObject(v: SlotValue | undefined): v is Exclude<SlotValue, string | Content[]> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

export function text(block: Block, slot: string): string | undefined {
  const v = block.slots[slot];
  return typeof v === "string" && v.trim() !== "" ? v : undefined;
}

export function media(block: Block, slot: string): Media | undefined {
  const v = block.slots[slot];
  return isObject(v) && v.kind === "media" ? v : undefined;
}

export function cta(block: Block, slot: string): Cta | undefined {
  const v = block.slots[slot];
  return isObject(v) && v.kind === "cta" ? v : undefined;
}

function list<K extends Content["kind"]>(block: Block, slot: string, kind: K): Extract<Content, { kind: K }>[] {
  const v = block.slots[slot];
  const items: Content[] = Array.isArray(v) ? v : isObject(v) && v.kind !== "media" && v.kind !== "cta" ? [v] : [];
  return items.filter((i): i is Extract<Content, { kind: K }> => i.kind === kind);
}

export const cards = (block: Block, slot: string) => list(block, slot, "card");
export const testimonials = (block: Block, slot: string) => list(block, slot, "testimonial");
export const parts = (block: Block, slot: string) => list(block, slot, "part");
export const galleryMedia = (block: Block, slot: string) => list(block, slot, "gallery_media");
export const card = (block: Block, slot: string): Card | undefined => cards(block, slot)[0];

/** The block's title: the placement's own heading if the team set one, else the title slot. */
export function title(block: Block, slot = "title"): string | undefined {
  return block.heading?.trim() || text(block, slot);
}

/** Whether the block is shown in a variant. A variant's code is the block's slug and its name
 * (class_grid_carousel), and its config may say the same ({"layout": "carousel"}, {"compact": true}), so a block
 * just asks for "carousel". */
export function isVariant(block: Block, name: string): boolean {
  const config = block.variant_config;
  return block.variant === name || block.variant === `${block.block_slug}_${name}`
    || config[name] === true || config.layout === name;
}
