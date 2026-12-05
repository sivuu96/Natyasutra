-- 011_composer_seed.sql: the zones, layouts, blocks, slots and CTA styles named in the architecture PDF.
-- These are STARTING VALUES for the design team to review, not final design:
--  - zones, layouts, the 12 core blocks and the 5 CTA styles come straight from sections 7 and 10;
--  - conversion_weight is a number for the PDF's words (Low 0.2, Low-Medium 0.3, Medium 0.5,
--    Medium-High 0.7, High 0.9);
--  - the CTA confidence ranges are placed against the PDF's bands (low to very high);
--  - slots are seeded only for the blocks whose slots the PDF names (7 of 12, and the
--    conversation prompt). The other blocks get theirs from the design team;
--  - blocks the PDF does not place in a zone are left inactive until a zone is assigned.
-- Safe to re-run (INSERT IGNORE).

INSERT IGNORE INTO cms_zone (code, name, purpose, sort_order, can_skip, can_promote, promote_confidence) VALUES
  ('orientation',  'Orientation',      'Tell the visitor where they are',                 1, 0, 0, NULL),
  ('context',      'Context and story','Create emotional connection and meaning',         2, 1, 0, NULL),
  ('exploration',  'Exploration',      'Let the visitor discover options',                3, 1, 0, NULL),
  ('guidance',     'Guidance',         'Help the visitor choose',                         4, 1, 0, NULL),
  ('proof',        'Proof and trust',  'Remove hesitation',                               5, 1, 0, NULL),
  ('decision',     'Decision',         'Convert interest into action',                    6, 0, 1, 0.65),
  ('continuation', 'Continuation',     'Keep the journey going',                          7, 1, 0, NULL);

INSERT IGNORE INTO cms_layout (code, name, structure, grid_spec, responsive_spec) VALUES
  ('hero',          'Hero',          'Full width. Large image or video with overlaid text.', NULL, NULL),
  ('story',         'Story',         'Two columns: image left, text right, or the reverse.', NULL, NULL),
  ('card_grid',     'Card grid',     'Three or four columns, then two, then one.',
     JSON_OBJECT('columns', JSON_OBJECT('desktop', JSON_ARRAY(3, 4), 'tablet', 2, 'mobile', 1),
                 'card', JSON_ARRAY('image','title','subtitle','meta','cta')),
     JSON_OBJECT('desktop', '3 or 4 columns', 'tablet', '2 columns', 'mobile', '1 column')),
  ('carousel',      'Carousel',      'Horizontally scrollable cards.', NULL, NULL),
  ('video_feature', 'Video feature', 'Large video player with supporting text alongside.', NULL, NULL),
  ('comparison',    'Comparison',    'Side-by-side comparison, as a table or cards.', NULL, NULL),
  ('testimonial',   'Testimonial',   'Quote-forward design with the student photo and text.', NULL, NULL),
  ('cta',           'Call to action','High contrast and centred, with a single focal point.', NULL, NULL);

INSERT IGNORE INTO cms_cta_style (code, label, aggressiveness, confidence_band, confidence_min, confidence_max, example_text) VALUES
  ('ghost',    'Ghost',    1, 'low',        0.00, 0.40, 'Learn more'),
  ('inline',   'Inline',   2, 'low_medium', 0.20, 0.60, 'Explore Mohiniyattam classes'),
  ('primary',  'Primary',  3, 'medium',     0.40, 0.65, 'Try your first class'),
  ('sticky',   'Sticky',   4, 'high',       0.65, 0.85, 'Sticky bottom bar: Enrol now'),
  ('floating', 'Floating', 5, 'very_high',  0.85, 1.00, 'Floating button that follows the scroll');

INSERT IGNORE INTO cms_block (slug, name, purpose, layout_id, suited_zones, conversion_weight, is_active)
SELECT b.slug, b.name, b.purpose, l.id, b.zones, b.weight, b.active
FROM (
  SELECT 'hero' AS slug, 'Hero' AS name, 'First impression. Orient and inspire.' AS purpose, 'hero' AS layout,
         JSON_ARRAY('orientation') AS zones, 0.30 AS weight, 1 AS active
  UNION ALL SELECT 'story', 'Story', 'Emotional narrative. Human connection.', 'story', JSON_ARRAY('context'), 0.20, 1
  UNION ALL SELECT 'dance_form_explorer', 'Dance form explorer', 'Discovery of dance traditions.', 'card_grid', JSON_ARRAY('exploration'), 0.20, 1
  UNION ALL SELECT 'guru_profile', 'Guru profile', 'Build trust in a specific teacher.', 'story', JSON_ARRAY('exploration','proof'), 0.50, 1
  UNION ALL SELECT 'class_grid', 'Class grid', 'Browse and compare classes.', 'card_grid', JSON_ARRAY('exploration'), 0.50, 1
  UNION ALL SELECT 'video_feature', 'Video feature', 'Sample content. Remove hesitation.', 'video_feature', NULL, 0.50, 0
  UNION ALL SELECT 'recommendation', 'Recommendation', 'Personalised suggestions from the intent engine.', 'carousel', JSON_ARRAY('guidance','continuation'), 0.70, 1
  UNION ALL SELECT 'testimonial', 'Testimonial', 'Social proof. Trust building.', 'testimonial', JSON_ARRAY('proof'), 0.50, 1
  UNION ALL SELECT 'student_story', 'Student story', 'Narrative social proof.', 'story', JSON_ARRAY('proof'), 0.50, 1
  UNION ALL SELECT 'event_feature', 'Event feature', 'Promote events and workshops.', 'hero', JSON_ARRAY('continuation'), 0.50, 1
  UNION ALL SELECT 'cta_banner', 'CTA banner', 'Convert interest into action.', 'cta', JSON_ARRAY('decision'), 0.90, 1
  UNION ALL SELECT 'conversation_prompt', 'Conversation prompt', 'Guide unsure visitors. A UI container the agent fills at runtime.', 'cta', JSON_ARRAY('guidance'), 0.50, 1
) b
JOIN cms_layout l ON l.code = b.layout;

INSERT IGNORE INTO cms_block_slot (block_id, slug, label, slot_type, content_type, ranking_signal, max_length, is_required, sort_order)
SELECT blk.id, s.slug, s.label, s.slot_type, s.content_type, s.ranking_signal, s.max_length, s.required, s.ord
FROM (
  SELECT 'hero' AS block, 'headline' AS slug, 'Headline' AS label, 'text' AS slot_type, NULL AS content_type, NULL AS ranking_signal, 80 AS max_length, 1 AS required, 1 AS ord
  UNION ALL SELECT 'hero', 'subheadline', 'Subheadline', 'text', NULL, NULL, 120, 1, 2
  UNION ALL SELECT 'hero', 'media', 'Image or video', 'media', NULL, NULL, NULL, 1, 3
  UNION ALL SELECT 'hero', 'cta_primary', 'Main button', 'cta', NULL, NULL, NULL, 1, 4
  UNION ALL SELECT 'hero', 'cta_secondary', 'Second link', 'cta', NULL, NULL, NULL, 0, 5
  UNION ALL SELECT 'class_grid', 'title', 'Title', 'text', NULL, NULL, 120, 1, 1
  UNION ALL SELECT 'class_grid', 'items', 'Classes', 'content_array', 'programme', 'relevance', 12, 1, 2
  UNION ALL SELECT 'testimonial', 'items', 'Testimonials', 'content_array', 'testimonial', 'relevance', 6, 1, 1
  UNION ALL SELECT 'cta_banner', 'headline', 'Headline', 'text', NULL, NULL, 80, 1, 1
  UNION ALL SELECT 'cta_banner', 'subheadline', 'Subheadline', 'text', NULL, NULL, 120, 0, 2
  UNION ALL SELECT 'cta_banner', 'cta', 'Button (label and link)', 'cta', NULL, NULL, NULL, 1, 3
  UNION ALL SELECT 'cta_banner', 'background_image', 'Background image', 'media', NULL, NULL, NULL, 0, 4
  UNION ALL SELECT 'guru_profile', 'photo', 'Photo', 'media', NULL, NULL, NULL, 1, 1
  UNION ALL SELECT 'guru_profile', 'name', 'Name', 'text', NULL, NULL, 80, 1, 2
  UNION ALL SELECT 'guru_profile', 'dance_form', 'Dance form', 'text', NULL, NULL, 60, 1, 3
  UNION ALL SELECT 'guru_profile', 'bio_short', 'Short biography', 'text', NULL, NULL, 300, 1, 4
  UNION ALL SELECT 'guru_profile', 'classes_link', 'Link to their classes', 'cta', NULL, NULL, NULL, 1, 5
  UNION ALL SELECT 'video_feature', 'video_url', 'Video', 'media', NULL, NULL, NULL, 1, 1
  UNION ALL SELECT 'video_feature', 'title', 'Title', 'text', NULL, NULL, 120, 1, 2
  UNION ALL SELECT 'video_feature', 'description', 'Description', 'text', NULL, NULL, 300, 0, 3
  UNION ALL SELECT 'video_feature', 'cta', 'Button', 'cta', NULL, NULL, NULL, 0, 4
  UNION ALL SELECT 'story', 'headline', 'Headline', 'text', NULL, NULL, 80, 1, 1
  UNION ALL SELECT 'story', 'body_text', 'Story text', 'text', NULL, NULL, 1200, 1, 2
  UNION ALL SELECT 'story', 'media', 'Image or video', 'media', NULL, NULL, NULL, 0, 3
  UNION ALL SELECT 'story', 'optional_quote', 'Quote', 'text', NULL, NULL, 240, 0, 4
  UNION ALL SELECT 'conversation_prompt', 'agent_message', 'What the agent says or asks', 'text', NULL, NULL, 400, 1, 1
  UNION ALL SELECT 'conversation_prompt', 'input_area', 'Where the visitor replies', 'text', NULL, NULL, NULL, 1, 2
) s
JOIN cms_block blk ON blk.slug = s.block;

-- The two variants the PDF names as examples. Others come from the design team.
INSERT IGNORE INTO cms_block_variant (block_id, slug, label, priority)
SELECT blk.id, v.slug, v.label, 100
FROM (
  SELECT 'hero' AS block, 'hero_image_overlay' AS slug, 'Hero with image overlay' AS label
  UNION ALL SELECT 'class_grid', 'class_grid_3col', 'Class grid, three columns'
) v
JOIN cms_block blk ON blk.slug = v.block;
