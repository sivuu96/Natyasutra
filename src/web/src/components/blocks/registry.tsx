import type { ComponentType } from "react";
import { CardGridBlock, Recommendation } from "./CardGridBlock";
import { ClassOverview } from "./ClassOverview";
import { CtaBanner } from "./CtaBanner";
import { Curriculum } from "./Curriculum";
import { EnrolPanel } from "./EnrolPanel";
import { EventFeature } from "./EventFeature";
import { GuruProfile } from "./GuruProfile";
import { Hero } from "./Hero";
import { ListingBlock } from "./ListingBlock";
import { MediaGallery } from "./MediaGallery";
import { RatingSummary } from "./RatingSummary";
import { RichTextBlock } from "./RichTextBlock";
import { Story } from "./Story";
import { StudentStory, Testimonials } from "./Testimonials";
import type { BlockProps } from "./types";
import { VideoFeature } from "./VideoFeature";

/** Which component renders each block (cms_block.slug). A block the API sends that is not here is a new block
 * the website doesn't know yet: see UnknownBlock. */
export const BLOCKS: Record<string, ComponentType<BlockProps>> = {
  hero: Hero,
  event_feature: EventFeature,
  story: Story,
  dance_form_explorer: CardGridBlock,
  class_grid: CardGridBlock,
  recommendation: Recommendation,
  listing: ListingBlock,
  cta_banner: CtaBanner,
  guru_profile: GuruProfile,
  student_story: StudentStory,
  testimonial: Testimonials,
  video_feature: VideoFeature,
  class_overview: ClassOverview,
  curriculum: Curriculum,
  enrol_panel: EnrolPanel,
  rating_summary: RatingSummary,
  rich_text: RichTextBlock,
  media_gallery: MediaGallery,
  // Not in use yet (cms_block.is_active = 0): the conversation needs the engine (step 6).
  conversation_prompt: () => null,
};

/** A block the website has no component for: nothing for visitors, a marked box while developing. */
export function UnknownBlock({ block }: BlockProps) {
  if (process.env.NODE_ENV === "production") return null;
  return (
    <div className="container-site py-6" data-unknown-block={block.block_slug}>
      <p className="rounded-xl border-2 border-dashed border-brand-gold p-4 text-sm">
        No component for block <code>{block.block_slug}</code> (layout {block.layout}).
      </p>
    </div>
  );
}

export function BlockView(props: BlockProps) {
  const Component = BLOCKS[props.block.block_slug] ?? UnknownBlock;
  return (
    <div data-block={props.block.block_slug} data-placement={props.block.placement_id} data-zone={props.block.zone}
      data-variant={props.block.variant ?? undefined}>
      <Component {...props} />
    </div>
  );
}
