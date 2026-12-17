-- 058_page_composer.sql: the page composer's compositions, and mudras as content.
--
-- Until now the cms_ tables held the design vocabulary only: zones, layouts, blocks, slots, variants and button
-- styles. Nothing said which blocks a page shows, in which zone, or what fills their slots. This file adds that:
--
--   cms_page_template   one row per page the composer builds: a fixed page of the site (Home, Gurus ...), or a
--                       template used by every page about one kind of subject (every class, every guru ...)
--   cms_placement       a block placed in a zone of a page, in order. A placement with visitor conditions
--                       replaces one baseline placement when the conditions match: personalisation changes what
--                       fills the page, never its structure (PDF section 4.3, the Fallback Principle)
--   cms_slot_fill       where one slot of one placement gets its content: the editor's text, a field of the
--                       page's subject, a query, a hand-picked list, or the recommendation engine
--   cms_slot_pick       the rows of a hand-picked list, in order
--
-- Why compositions are data although the PDF says the composer uses no configuration tables (ADR-009): every
-- page needs a neutral baseline that works with no intent, editors choose the homepage's words and featured
-- classes, and phase 1 of the roadmap is a static site. The composer still reasons from block metadata and intent
-- when it picks between a baseline placement and its replacements.
--
-- What may go in each slot (sources, subjects, filters) is checked in code, in admin/app/fill_rules.py, which the
-- admin and the public site API share. The config column of cms_slot_fill is JSON for that reason.
--
-- Mudras (hand gestures) become content: a new cnt_item kind, cnt_mudra for their own facts, and dim_mudra_group
-- for the two groups of the Abhinaya Darpana (single-hand and two-hand). The 52 mudras are seeded as drafts
-- with their names and meanings. The team adds the pictures and text and publishes them.
--
-- The rest of the file is seed: the blocks the three reference pages need beyond the PDF's 12, slots for the
-- blocks the PDF left without (open questions 34 and 35), and a baseline composition for every page.

-- ---------------------------------------------------------------------------------------------------------------
-- Mudras
-- ---------------------------------------------------------------------------------------------------------------

-- The groups of mudras. More than a plain list (semantic-model.md 4.4): a group has its own page on the site, so
-- it carries the text and picture for that page.
CREATE TABLE dim_mudra_group (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  label varchar(120) NOT NULL,
  description varchar(500) DEFAULT NULL,
  image_key varchar(500) DEFAULT NULL,
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  PRIMARY KEY (id),
  UNIQUE KEY uq_mudra_group_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

ALTER TABLE cnt_item
  MODIFY COLUMN kind enum('collection','media','article','product','page','mudra') NOT NULL;

-- A mudra's own facts. Its name, slug, text, pictures and publish state are on cnt_item, as for all content.
-- Columns:
--   meaning: what the name means, for example Flag for Pataka
--   display_order: its place in its group, as the Abhinaya Darpana lists them
CREATE TABLE cnt_mudra (
  item_id bigint unsigned NOT NULL,
  group_id smallint unsigned NOT NULL,
  meaning varchar(120) DEFAULT NULL,
  display_order smallint unsigned NOT NULL DEFAULT '0',
  PRIMARY KEY (item_id),
  KEY ix_mudra_group (group_id,display_order),
  CONSTRAINT fk_mudra_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_mudra_group FOREIGN KEY (group_id) REFERENCES dim_mudra_group (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- ---------------------------------------------------------------------------------------------------------------
-- Compositions
-- ---------------------------------------------------------------------------------------------------------------

-- A page the composer builds.
-- Columns:
--   site_page_id: a fixed page of the site (cnt_site_page holds its address and search-engine text)
--   subject: or, the kind of thing every page of this template is about (fill_rules.PAGE_SUBJECTS)
--   route_prefix: for a subject template, where its pages live: /gurus gives /gurus/{slug}
CREATE TABLE cms_page_template (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  name varchar(120) NOT NULL,
  site_page_id smallint unsigned DEFAULT NULL,
  subject varchar(40) DEFAULT NULL,
  route_prefix varchar(190) DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_template_code (code),
  UNIQUE KEY uq_template_site_page (site_page_id),
  UNIQUE KEY uq_template_subject (subject),
  UNIQUE KEY uq_template_route (route_prefix),
  KEY fk_template_updated_by (updated_by),
  CONSTRAINT fk_template_site_page FOREIGN KEY (site_page_id) REFERENCES cnt_site_page (id),
  CONSTRAINT fk_template_updated_by FOREIGN KEY (updated_by) REFERENCES usr_accounts (id),
  CONSTRAINT ck_template_one_kind CHECK ((site_page_id IS NULL) <> (subject IS NULL)),
  CONSTRAINT ck_template_route CHECK ((subject IS NULL) = (route_prefix IS NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- A block placed in a zone of a page.
-- Columns:
--   sort_order: its place among the zone's placements
--   heading: an optional heading shown above the block
--   starts_at, ends_at: shown only between these times, India time (for example a festival banner)
--   replaces_placement_id: a personalised placement. It takes the place of that baseline placement when the
--                          visitor matches the conditions below. A baseline placement has no conditions
--   experience_id, learning_states, confidence_min, confidence_max: the conditions. learning_states is a JSON
--                          list of learning state numbers 1 to 6. NULL means any
--   priority: among replacements that all match, the highest wins
CREATE TABLE cms_placement (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  template_id smallint unsigned NOT NULL,
  zone_id smallint unsigned NOT NULL,
  block_id bigint unsigned NOT NULL,
  variant_id bigint unsigned DEFAULT NULL,
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  heading varchar(160) DEFAULT NULL,
  starts_at datetime DEFAULT NULL,
  ends_at datetime DEFAULT NULL,
  replaces_placement_id bigint unsigned DEFAULT NULL,
  experience_id smallint unsigned DEFAULT NULL,
  learning_states json DEFAULT NULL,
  confidence_min decimal(3,2) DEFAULT NULL,
  confidence_max decimal(3,2) DEFAULT NULL,
  priority smallint unsigned NOT NULL DEFAULT '100',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  KEY ix_placement_page (template_id,zone_id,sort_order),
  KEY fk_placement_zone (zone_id),
  KEY fk_placement_block (block_id),
  KEY fk_placement_variant (variant_id),
  KEY fk_placement_replaces (replaces_placement_id),
  KEY fk_placement_experience (experience_id),
  KEY fk_placement_updated_by (updated_by),
  CONSTRAINT fk_placement_template FOREIGN KEY (template_id) REFERENCES cms_page_template (id),
  CONSTRAINT fk_placement_zone FOREIGN KEY (zone_id) REFERENCES cms_zone (id),
  CONSTRAINT fk_placement_block FOREIGN KEY (block_id) REFERENCES cms_block (id),
  CONSTRAINT fk_placement_variant FOREIGN KEY (variant_id) REFERENCES cms_block_variant (id),
  CONSTRAINT fk_placement_replaces FOREIGN KEY (replaces_placement_id) REFERENCES cms_placement (id),
  CONSTRAINT fk_placement_experience FOREIGN KEY (experience_id) REFERENCES dim_experience (id),
  CONSTRAINT fk_placement_updated_by FOREIGN KEY (updated_by) REFERENCES usr_accounts (id),
  CONSTRAINT ck_placement_confidence CHECK (((confidence_min IS NULL) OR (confidence_max IS NULL)
                                             OR (confidence_min <= confidence_max))),
  CONSTRAINT ck_placement_window CHECK (((starts_at IS NULL) OR (ends_at IS NULL) OR (starts_at < ends_at))),
  CONSTRAINT ck_placement_conditions CHECK (((replaces_placement_id IS NOT NULL)
                                             OR ((experience_id IS NULL) AND (learning_states IS NULL)
                                                 AND (confidence_min IS NULL) AND (confidence_max IS NULL))))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Where one slot of one placement gets its content. A slot with no fill uses the slot's fallback_value, and a
-- block whose required slots end up empty is left off the page.
-- Columns:
--   source: text, entity, query, picked or recommend (fill_rules.py says which suit which slot)
--   config: text {"text"}, a button {"label", "url", "style"}, a picture {"image_key"} or video {"video_url"},
--           entity {"field"}, query and recommend {"subject", filters, "sort", "limit"}. NULL for picked
CREATE TABLE cms_slot_fill (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  placement_id bigint unsigned NOT NULL,
  slot_id bigint unsigned NOT NULL,
  source enum('text','entity','query','picked','recommend') NOT NULL,
  config json DEFAULT NULL,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_fill_placement_slot (placement_id,slot_id),
  KEY fk_fill_slot (slot_id),
  CONSTRAINT fk_fill_placement FOREIGN KEY (placement_id) REFERENCES cms_placement (id),
  CONSTRAINT fk_fill_slot FOREIGN KEY (slot_id) REFERENCES cms_block_slot (id),
  CONSTRAINT ck_fill_picked_no_config CHECK (((source <> 'picked') OR (config IS NULL)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- One row of a hand-picked list. Each row points at exactly one thing: an item (a class, video, dance form,
-- mudra ...), a guru or artist, or a review (for testimonials).
CREATE TABLE cms_slot_pick (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  fill_id bigint unsigned NOT NULL,
  position smallint unsigned NOT NULL,
  item_id bigint unsigned DEFAULT NULL,
  contributor_id bigint unsigned DEFAULT NULL,
  review_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_pick_position (fill_id,position),
  KEY fk_pick_item (item_id),
  KEY fk_pick_contributor (contributor_id),
  KEY fk_pick_review (review_id),
  CONSTRAINT fk_pick_fill FOREIGN KEY (fill_id) REFERENCES cms_slot_fill (id),
  CONSTRAINT fk_pick_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_pick_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_pick_review FOREIGN KEY (review_id) REFERENCES eng_rating_review (id),
  CONSTRAINT ck_pick_one CHECK ((item_id IS NOT NULL) + (contributor_id IS NOT NULL) + (review_id IS NOT NULL) = 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- A click can be traced to the placement that showed it, not only the block and slot (content-model.md section 10).
ALTER TABLE eng_events
  ADD COLUMN placement_id bigint unsigned DEFAULT NULL AFTER placement_slot_id,
  ADD KEY fk_events_placement (placement_id),
  ADD CONSTRAINT fk_events_placement FOREIGN KEY (placement_id) REFERENCES cms_placement (id);

-- ---------------------------------------------------------------------------------------------------------------
-- Blocks: what the PDF left open, and the blocks the reference pages need beyond its 12
-- ---------------------------------------------------------------------------------------------------------------

-- The video feature belongs in Exploration (the guru and class pages) and Continuation (free videos), as in the
-- PDF's compositions (open question 34). The guru profile also opens a guru's page, in Context (PDF 8.2). The
-- conversation prompt waits for the agent.
UPDATE cms_block SET suited_zones = '["exploration", "continuation"]', is_active = 1 WHERE slug = 'video_feature';

UPDATE cms_block SET suited_zones = '["context", "exploration", "proof"]' WHERE slug = 'guru_profile';

UPDATE cms_block SET suited_zones = '["exploration", "continuation"]' WHERE slug = 'event_feature';

-- Related content closes most pages (PDF 7.4: Continuation, "Next class, Related content"), so the grids suit it
-- too: "Other gurus you might like", "Other dance forms".
UPDATE cms_block SET suited_zones = '["exploration", "continuation"]' WHERE slug = 'class_grid';

UPDATE cms_block SET suited_zones = '["exploration", "continuation"]' WHERE slug = 'dance_form_explorer';

UPDATE cms_block SET is_active = 0 WHERE slug = 'conversation_prompt';

-- The class grid shows any cards, so the same block shows classes, gurus, videos, albums or news (the PDF's
-- content swap test). Its name stays, as the PDF uses it.
UPDATE cms_block SET name = 'Class grid (any cards)',
  purpose = 'Browse and compare classes, or any other cards: gurus, videos, albums, news.' WHERE slug = 'class_grid';

UPDATE cms_block_slot SET content_type = 'card', label = 'Cards' WHERE id = 2;

-- The hero and event pictures fall back to the site's default picture, so a page without one still opens.
UPDATE cms_block_slot SET fallback_value = '{"image_key": "site/defaults/hero.webp"}' WHERE id = 16;

INSERT INTO cms_block (id, slug, name, purpose, layout_id, suited_zones, suited_learning_states, confidence_min, confidence_max, conversion_weight, cta_config, is_active) VALUES
  (13, 'class_overview', 'Class overview', 'What you will learn, who it is for, and what is included.', 2, '["context"]', NULL, NULL, NULL, 0.40, NULL, 1),
  (14, 'curriculum', 'Curriculum', 'The lessons of a class, or the tracks of an album, in order.', 6, '["exploration"]', NULL, NULL, NULL, 0.40, NULL, 1),
  (15, 'enrol_panel', 'Enrol panel', 'Price, what is included, and the button to enrol or buy. Sticky when the decision zone is promoted.', 8, '["decision"]', NULL, NULL, NULL, 0.95, NULL, 1),
  (16, 'rating_summary', 'Rating summary', 'Stars and the number of ratings.', 7, '["proof"]', NULL, NULL, NULL, 0.50, NULL, 1),
  (17, 'listing', 'Listing', 'A grid of cards with filters and pages, for the listing pages and search.', 3, '["exploration"]', NULL, NULL, NULL, 0.40, NULL, 1),
  (18, 'rich_text', 'Rich text', 'Long reading: an article, a page, the about page.', 2, '["context", "exploration"]', NULL, NULL, NULL, 0.10, NULL, 1),
  (19, 'media_gallery', 'Media gallery', 'The photos and videos of a gallery section.', 3, '["exploration"]', NULL, NULL, NULL, 0.10, NULL, 1);

INSERT INTO cms_block_slot (id, block_id, slug, label, slot_type, content_type, ranking_signal, max_length, fallback_value, is_required, sort_order) VALUES
  (28, 1, 'title', 'Title', 'text', NULL, NULL, 120, NULL, 0, 1),
  (29, 1, 'items', 'Dance forms', 'content_array', 'dance_form', 'relevance', 12, NULL, 1, 2),
  (30, 2, 'view_all', 'View all link', 'cta', NULL, NULL, NULL, NULL, 0, 3),
  (31, 3, 'title', 'Title', 'text', NULL, NULL, 120, NULL, 0, 1),
  (32, 3, 'items', 'Suggestions', 'content_array', 'card', 'relevance', 12, NULL, 1, 2),
  (33, 4, 'cta_secondary', 'Second button', 'cta', NULL, NULL, NULL, NULL, 0, 5),
  (34, 7, 'eyebrow', 'Small line above the headline', 'text', NULL, NULL, 60, NULL, 0, 1),
  (35, 7, 'headline', 'Headline', 'text', NULL, NULL, 80, NULL, 1, 2),
  (36, 7, 'subheadline', 'Subheadline', 'text', NULL, NULL, 160, NULL, 0, 3),
  (37, 7, 'media', 'Image or video', 'media', NULL, NULL, NULL, '{"image_key": "site/defaults/hero.webp"}', 1, 4),
  (38, 7, 'cta', 'Button', 'cta', NULL, NULL, NULL, NULL, 1, 5),
  (39, 7, 'event', 'The workshop or webinar', 'content_ref', 'event', 'starts_soon', NULL, NULL, 0, 6),
  (40, 10, 'title', 'Title', 'text', NULL, NULL, 120, NULL, 0, 1),
  (41, 10, 'story', 'The student''s story', 'content_ref', 'testimonial', 'rating', NULL, NULL, 1, 2),
  (42, 11, 'title', 'Title', 'text', NULL, NULL, 120, NULL, 0, 0),
  (43, 13, 'title', 'Title', 'text', NULL, NULL, 120, NULL, 0, 1),
  (44, 13, 'what_you_learn', 'What you will learn', 'text', NULL, NULL, 3000, NULL, 1, 2),
  (45, 13, 'who_its_for', 'Who it is for', 'text', NULL, NULL, 1500, NULL, 0, 3),
  (46, 13, 'includes', 'What is included', 'text', NULL, NULL, 1500, NULL, 0, 4),
  (47, 13, 'media', 'Image or video', 'media', NULL, NULL, NULL, NULL, 0, 5),
  (48, 14, 'title', 'Title', 'text', NULL, NULL, 120, NULL, 0, 1),
  (49, 14, 'parts', 'Lessons or tracks', 'content_array', 'part', NULL, 500, NULL, 1, 2),
  (50, 15, 'title', 'Title', 'text', NULL, NULL, 120, NULL, 0, 1),
  (51, 15, 'offer', 'What is on offer', 'content_ref', 'card', NULL, NULL, NULL, 1, 2),
  (52, 15, 'cta', 'Button', 'cta', NULL, NULL, NULL, NULL, 1, 3),
  (53, 16, 'rated', 'What is rated', 'content_ref', 'card', NULL, NULL, NULL, 1, 1),
  (54, 17, 'title', 'Title', 'text', NULL, NULL, 120, NULL, 0, 1),
  (55, 17, 'results', 'Cards', 'content_array', 'card', 'relevance', 48, NULL, 1, 2),
  (56, 18, 'title', 'Title', 'text', NULL, NULL, 160, NULL, 0, 1),
  (57, 18, 'body', 'Text', 'text', NULL, NULL, 60000, NULL, 1, 2),
  (58, 18, 'media', 'Image or video', 'media', NULL, NULL, NULL, NULL, 0, 3),
  (59, 19, 'title', 'Title', 'text', NULL, NULL, 120, NULL, 0, 1),
  (60, 19, 'media', 'Photos and videos', 'content_array', 'gallery_media', NULL, 1000, NULL, 1, 2);

INSERT INTO cms_block_variant (id, block_id, slug, label, suited_learning_states, confidence_min, confidence_max, priority, config, is_active) VALUES
  (3, 9, 'guru_profile_full', 'Guru profile, full', NULL, NULL, NULL, 100, NULL, 1),
  (4, 9, 'guru_profile_compact', 'Guru profile, compact', NULL, NULL, NULL, 90, '{"compact": true}', 1),
  (5, 2, 'class_grid_carousel', 'Class grid as a carousel', NULL, NULL, NULL, 90, '{"layout": "carousel"}', 1);

-- ---------------------------------------------------------------------------------------------------------------
-- Mudras: the two groups and the 52 mudras of the Abhinaya Darpana, as drafts
-- ---------------------------------------------------------------------------------------------------------------

INSERT INTO dim_mudra_group (id, code, label, description, image_key, sort_order, is_active) VALUES
  (1, 'asamyuta-hasta', 'Asamyuta hasta mudras', 'The 28 single-hand gestures.', NULL, 1, 1),
  (2, 'samyuta-hasta', 'Samyuta hasta mudras', 'The 24 two-hand gestures.', NULL, 2, 1);

-- The 52 mudras, as drafts. Three meanings, of Kangula, Chatura and Katakavardhana, are left for the team.
INSERT INTO cnt_item (kind, slug, title, status, visibility) VALUES
  ('mudra', 'pataka', 'Pataka', 'draft', 'public'),
  ('mudra', 'tripataka', 'Tripataka', 'draft', 'public'),
  ('mudra', 'ardhapataka', 'Ardhapataka', 'draft', 'public'),
  ('mudra', 'kartarimukha', 'Kartarimukha', 'draft', 'public'),
  ('mudra', 'mayura', 'Mayura', 'draft', 'public'),
  ('mudra', 'ardhachandra', 'Ardhachandra', 'draft', 'public'),
  ('mudra', 'arala', 'Arala', 'draft', 'public'),
  ('mudra', 'shukatunda', 'Shukatunda', 'draft', 'public'),
  ('mudra', 'mushti', 'Mushti', 'draft', 'public'),
  ('mudra', 'shikhara', 'Shikhara', 'draft', 'public'),
  ('mudra', 'kapittha', 'Kapittha', 'draft', 'public'),
  ('mudra', 'katakamukha', 'Katakamukha', 'draft', 'public'),
  ('mudra', 'suchi', 'Suchi', 'draft', 'public'),
  ('mudra', 'chandrakala', 'Chandrakala', 'draft', 'public'),
  ('mudra', 'padmakosha', 'Padmakosha', 'draft', 'public'),
  ('mudra', 'sarpashirsha', 'Sarpashirsha', 'draft', 'public'),
  ('mudra', 'mrigashirsha', 'Mrigashirsha', 'draft', 'public'),
  ('mudra', 'simhamukha', 'Simhamukha', 'draft', 'public'),
  ('mudra', 'kangula', 'Kangula', 'draft', 'public'),
  ('mudra', 'alapadma', 'Alapadma', 'draft', 'public'),
  ('mudra', 'chatura', 'Chatura', 'draft', 'public'),
  ('mudra', 'bhramara', 'Bhramara', 'draft', 'public'),
  ('mudra', 'hamsasya', 'Hamsasya', 'draft', 'public'),
  ('mudra', 'hamsapaksha', 'Hamsapaksha', 'draft', 'public'),
  ('mudra', 'sandamsha', 'Sandamsha', 'draft', 'public'),
  ('mudra', 'mukula', 'Mukula', 'draft', 'public'),
  ('mudra', 'tamrachuda', 'Tamrachuda', 'draft', 'public'),
  ('mudra', 'trishula', 'Trishula', 'draft', 'public'),
  ('mudra', 'anjali', 'Anjali', 'draft', 'public'),
  ('mudra', 'kapota', 'Kapota', 'draft', 'public'),
  ('mudra', 'karkata', 'Karkata', 'draft', 'public'),
  ('mudra', 'swastika', 'Swastika', 'draft', 'public'),
  ('mudra', 'dola', 'Dola', 'draft', 'public'),
  ('mudra', 'pushpaputa', 'Pushpaputa', 'draft', 'public'),
  ('mudra', 'utsanga', 'Utsanga', 'draft', 'public'),
  ('mudra', 'shivalinga', 'Shivalinga', 'draft', 'public'),
  ('mudra', 'katakavardhana', 'Katakavardhana', 'draft', 'public'),
  ('mudra', 'kartariswastika', 'Kartariswastika', 'draft', 'public'),
  ('mudra', 'shakata', 'Shakata', 'draft', 'public'),
  ('mudra', 'shankha', 'Shankha', 'draft', 'public'),
  ('mudra', 'chakra', 'Chakra', 'draft', 'public'),
  ('mudra', 'samputa', 'Samputa', 'draft', 'public'),
  ('mudra', 'pasha', 'Pasha', 'draft', 'public'),
  ('mudra', 'kilaka', 'Kilaka', 'draft', 'public'),
  ('mudra', 'matsya', 'Matsya', 'draft', 'public'),
  ('mudra', 'kurma', 'Kurma', 'draft', 'public'),
  ('mudra', 'varaha', 'Varaha', 'draft', 'public'),
  ('mudra', 'garuda', 'Garuda', 'draft', 'public'),
  ('mudra', 'nagabandha', 'Nagabandha', 'draft', 'public'),
  ('mudra', 'khatva', 'Khatva', 'draft', 'public'),
  ('mudra', 'bherunda', 'Bherunda', 'draft', 'public'),
  ('mudra', 'avahittha', 'Avahittha', 'draft', 'public');

INSERT INTO cnt_mudra (item_id, group_id, meaning, display_order)
SELECT i.id, g.id, m.meaning, m.n FROM (
  SELECT 'pataka' AS slug, 'asamyuta-hasta' AS grp, 'Flag' AS meaning, 1 AS n
  UNION ALL SELECT 'tripataka' AS slug, 'asamyuta-hasta' AS grp, 'Three parts of the flag' AS meaning, 2 AS n
  UNION ALL SELECT 'ardhapataka' AS slug, 'asamyuta-hasta' AS grp, 'Half flag' AS meaning, 3 AS n
  UNION ALL SELECT 'kartarimukha' AS slug, 'asamyuta-hasta' AS grp, 'Scissors'' face' AS meaning, 4 AS n
  UNION ALL SELECT 'mayura' AS slug, 'asamyuta-hasta' AS grp, 'Peacock' AS meaning, 5 AS n
  UNION ALL SELECT 'ardhachandra' AS slug, 'asamyuta-hasta' AS grp, 'Half moon' AS meaning, 6 AS n
  UNION ALL SELECT 'arala' AS slug, 'asamyuta-hasta' AS grp, 'Bent' AS meaning, 7 AS n
  UNION ALL SELECT 'shukatunda' AS slug, 'asamyuta-hasta' AS grp, 'Parrot''s beak' AS meaning, 8 AS n
  UNION ALL SELECT 'mushti' AS slug, 'asamyuta-hasta' AS grp, 'Fist' AS meaning, 9 AS n
  UNION ALL SELECT 'shikhara' AS slug, 'asamyuta-hasta' AS grp, 'Peak' AS meaning, 10 AS n
  UNION ALL SELECT 'kapittha' AS slug, 'asamyuta-hasta' AS grp, 'Wood apple' AS meaning, 11 AS n
  UNION ALL SELECT 'katakamukha' AS slug, 'asamyuta-hasta' AS grp, 'Opening in a bracelet' AS meaning, 12 AS n
  UNION ALL SELECT 'suchi' AS slug, 'asamyuta-hasta' AS grp, 'Needle' AS meaning, 13 AS n
  UNION ALL SELECT 'chandrakala' AS slug, 'asamyuta-hasta' AS grp, 'Digit of the moon' AS meaning, 14 AS n
  UNION ALL SELECT 'padmakosha' AS slug, 'asamyuta-hasta' AS grp, 'Lotus bud' AS meaning, 15 AS n
  UNION ALL SELECT 'sarpashirsha' AS slug, 'asamyuta-hasta' AS grp, 'Snake''s head' AS meaning, 16 AS n
  UNION ALL SELECT 'mrigashirsha' AS slug, 'asamyuta-hasta' AS grp, 'Deer''s head' AS meaning, 17 AS n
  UNION ALL SELECT 'simhamukha' AS slug, 'asamyuta-hasta' AS grp, 'Lion''s face' AS meaning, 18 AS n
  UNION ALL SELECT 'kangula' AS slug, 'asamyuta-hasta' AS grp, NULL AS meaning, 19 AS n
  UNION ALL SELECT 'alapadma' AS slug, 'asamyuta-hasta' AS grp, 'Full-blown lotus' AS meaning, 20 AS n
  UNION ALL SELECT 'chatura' AS slug, 'asamyuta-hasta' AS grp, NULL AS meaning, 21 AS n
  UNION ALL SELECT 'bhramara' AS slug, 'asamyuta-hasta' AS grp, 'Bee' AS meaning, 22 AS n
  UNION ALL SELECT 'hamsasya' AS slug, 'asamyuta-hasta' AS grp, 'Swan''s beak' AS meaning, 23 AS n
  UNION ALL SELECT 'hamsapaksha' AS slug, 'asamyuta-hasta' AS grp, 'Swan''s wing' AS meaning, 24 AS n
  UNION ALL SELECT 'sandamsha' AS slug, 'asamyuta-hasta' AS grp, 'Tongs' AS meaning, 25 AS n
  UNION ALL SELECT 'mukula' AS slug, 'asamyuta-hasta' AS grp, 'Bud' AS meaning, 26 AS n
  UNION ALL SELECT 'tamrachuda' AS slug, 'asamyuta-hasta' AS grp, 'Rooster' AS meaning, 27 AS n
  UNION ALL SELECT 'trishula' AS slug, 'asamyuta-hasta' AS grp, 'Trident' AS meaning, 28 AS n
  UNION ALL SELECT 'anjali' AS slug, 'samyuta-hasta' AS grp, 'Salutation' AS meaning, 1 AS n
  UNION ALL SELECT 'kapota' AS slug, 'samyuta-hasta' AS grp, 'Dove' AS meaning, 2 AS n
  UNION ALL SELECT 'karkata' AS slug, 'samyuta-hasta' AS grp, 'Crab' AS meaning, 3 AS n
  UNION ALL SELECT 'swastika' AS slug, 'samyuta-hasta' AS grp, 'Crossed hands' AS meaning, 4 AS n
  UNION ALL SELECT 'dola' AS slug, 'samyuta-hasta' AS grp, 'Swing' AS meaning, 5 AS n
  UNION ALL SELECT 'pushpaputa' AS slug, 'samyuta-hasta' AS grp, 'Offering of flowers' AS meaning, 6 AS n
  UNION ALL SELECT 'utsanga' AS slug, 'samyuta-hasta' AS grp, 'Embrace' AS meaning, 7 AS n
  UNION ALL SELECT 'shivalinga' AS slug, 'samyuta-hasta' AS grp, 'Shiva''s linga' AS meaning, 8 AS n
  UNION ALL SELECT 'katakavardhana' AS slug, 'samyuta-hasta' AS grp, NULL AS meaning, 9 AS n
  UNION ALL SELECT 'kartariswastika' AS slug, 'samyuta-hasta' AS grp, 'Crossed scissors' AS meaning, 10 AS n
  UNION ALL SELECT 'shakata' AS slug, 'samyuta-hasta' AS grp, 'Cart' AS meaning, 11 AS n
  UNION ALL SELECT 'shankha' AS slug, 'samyuta-hasta' AS grp, 'Conch' AS meaning, 12 AS n
  UNION ALL SELECT 'chakra' AS slug, 'samyuta-hasta' AS grp, 'Discus' AS meaning, 13 AS n
  UNION ALL SELECT 'samputa' AS slug, 'samyuta-hasta' AS grp, 'Casket' AS meaning, 14 AS n
  UNION ALL SELECT 'pasha' AS slug, 'samyuta-hasta' AS grp, 'Noose' AS meaning, 15 AS n
  UNION ALL SELECT 'kilaka' AS slug, 'samyuta-hasta' AS grp, 'Bond' AS meaning, 16 AS n
  UNION ALL SELECT 'matsya' AS slug, 'samyuta-hasta' AS grp, 'Fish' AS meaning, 17 AS n
  UNION ALL SELECT 'kurma' AS slug, 'samyuta-hasta' AS grp, 'Tortoise' AS meaning, 18 AS n
  UNION ALL SELECT 'varaha' AS slug, 'samyuta-hasta' AS grp, 'Boar' AS meaning, 19 AS n
  UNION ALL SELECT 'garuda' AS slug, 'samyuta-hasta' AS grp, 'Eagle' AS meaning, 20 AS n
  UNION ALL SELECT 'nagabandha' AS slug, 'samyuta-hasta' AS grp, 'Serpents entwined' AS meaning, 21 AS n
  UNION ALL SELECT 'khatva' AS slug, 'samyuta-hasta' AS grp, 'Cot' AS meaning, 22 AS n
  UNION ALL SELECT 'bherunda' AS slug, 'samyuta-hasta' AS grp, 'Pair of birds' AS meaning, 23 AS n
  UNION ALL SELECT 'avahittha' AS slug, 'samyuta-hasta' AS grp, 'Dissimulation' AS meaning, 24 AS n
) m
JOIN cnt_item i ON i.kind = 'mudra' AND i.slug = m.slug
JOIN dim_mudra_group g ON g.code = m.grp;

-- Fixed pages the site needs that the first list did not have. Added only if missing, as the team may have added them.
INSERT INTO cnt_site_page (path, name, sort_order)
SELECT '/search', 'Search', 20 FROM DUAL
WHERE NOT EXISTS (SELECT 1 FROM cnt_site_page WHERE path = '/search');

INSERT INTO cnt_site_page (path, name, sort_order)
SELECT '/mudras', 'Mudras', 20 FROM DUAL
WHERE NOT EXISTS (SELECT 1 FROM cnt_site_page WHERE path = '/mudras');

-- The page templates. A fixed page is found by its address, which is in the first list or was added just above.
INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 1, 'home', 'Home', id FROM cnt_site_page WHERE path = '/';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 2, 'dance_classes', 'Dance classes', id FROM cnt_site_page WHERE path = '/dance-classes';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 3, 'beyond_dance', 'Beyond Dance', id FROM cnt_site_page WHERE path = '/beyond-dance';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 4, 'workshops', 'Workshops', id FROM cnt_site_page WHERE path = '/workshops';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 5, 'free', 'Free', id FROM cnt_site_page WHERE path = '/free';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 6, 'music', 'Music', id FROM cnt_site_page WHERE path = '/music';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 7, 'gurus', 'Gurus', id FROM cnt_site_page WHERE path = '/gurus';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 8, 'shop', 'Shop', id FROM cnt_site_page WHERE path = '/shop';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 9, 'latest', 'Latest', id FROM cnt_site_page WHERE path = '/latest';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 10, 'photo_gallery', 'Photo gallery', id FROM cnt_site_page WHERE path = '/photo-gallery';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 11, 'video_gallery', 'Video gallery', id FROM cnt_site_page WHERE path = '/video-gallery';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 12, 'search', 'Search', id FROM cnt_site_page WHERE path = '/search';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 13, 'mudras', 'Mudras', id FROM cnt_site_page WHERE path = '/mudras';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 14, 'about', 'About us', id FROM cnt_site_page WHERE path = '/about';

INSERT INTO cms_page_template (id, code, name, site_page_id)
SELECT 15, 'contact', 'Contact us', id FROM cnt_site_page WHERE path = '/contact';

INSERT INTO cms_page_template (id, code, name, subject, route_prefix) VALUES
  (16, 'class', 'Class', 'class', '/classes'),
  (17, 'guru', 'Guru', 'guru', '/gurus'),
  (18, 'dance_form', 'Dance form', 'dance_form', '/art-forms'),
  (19, 'video', 'Video', 'video', '/videos'),
  (20, 'playlist', 'Free video series', 'playlist', '/free'),
  (21, 'album', 'Music album', 'album', '/music'),
  (22, 'collection', 'Collection or project', 'collection', '/collections'),
  (23, 'gallery', 'Gallery section', 'gallery', '/galleries'),
  (24, 'article', 'Article', 'article', '/latest'),
  (25, 'product', 'Product', 'product', '/shop'),
  (26, 'page', 'Page', 'page', '/pages'),
  (27, 'mudra', 'Mudra', 'mudra', '/mudra'),
  (28, 'mudra_group', 'Mudra group', 'mudra_group', '/mudras');

-- The baseline of every page: blocks by zone, in order. Ids are fixed here so the fills below can refer to them.
INSERT INTO cms_placement (id, template_id, zone_id, block_id, variant_id, sort_order) VALUES
  (1, 1, 1, 6, NULL, 1),
  (2, 1, 2, 8, NULL, 1),
  (3, 1, 3, 1, NULL, 1),
  (4, 1, 3, 2, 5, 2),
  (5, 1, 3, 2, NULL, 3),
  (6, 1, 4, 3, NULL, 1),
  (7, 1, 5, 11, NULL, 1),
  (8, 1, 6, 4, NULL, 1),
  (9, 1, 7, 7, NULL, 1),
  (10, 1, 7, 2, 5, 2),
  (11, 1, 7, 2, NULL, 3),
  (12, 2, 1, 6, NULL, 1),
  (13, 2, 3, 17, NULL, 1),
  (14, 2, 5, 11, NULL, 1),
  (15, 2, 6, 4, NULL, 1),
  (16, 3, 1, 6, NULL, 1),
  (17, 3, 3, 17, NULL, 1),
  (18, 3, 6, 4, NULL, 1),
  (19, 4, 1, 6, NULL, 1),
  (20, 4, 3, 17, NULL, 1),
  (21, 4, 6, 4, NULL, 1),
  (22, 5, 1, 6, NULL, 1),
  (23, 5, 3, 17, NULL, 1),
  (24, 5, 7, 2, 5, 1),
  (25, 5, 6, 4, NULL, 1),
  (26, 6, 1, 6, NULL, 1),
  (27, 6, 3, 17, NULL, 1),
  (28, 6, 7, 2, NULL, 1),
  (29, 6, 6, 4, NULL, 1),
  (30, 7, 1, 6, NULL, 1),
  (31, 7, 3, 17, NULL, 1),
  (32, 7, 5, 11, NULL, 1),
  (33, 7, 6, 4, NULL, 1),
  (34, 8, 1, 6, NULL, 1),
  (35, 8, 3, 17, NULL, 1),
  (36, 8, 6, 4, NULL, 1),
  (37, 9, 1, 6, NULL, 1),
  (38, 9, 3, 17, NULL, 1),
  (39, 9, 6, 4, NULL, 1),
  (40, 10, 1, 6, NULL, 1),
  (41, 10, 3, 17, NULL, 1),
  (42, 10, 6, 4, NULL, 1),
  (43, 11, 1, 6, NULL, 1),
  (44, 11, 3, 17, NULL, 1),
  (45, 11, 6, 4, NULL, 1),
  (46, 12, 1, 6, NULL, 1),
  (47, 12, 3, 17, NULL, 1),
  (48, 12, 6, 4, NULL, 1),
  (49, 13, 1, 6, NULL, 1),
  (50, 13, 3, 2, NULL, 1),
  (51, 13, 6, 4, NULL, 1),
  (52, 14, 1, 6, NULL, 1),
  (53, 14, 2, 8, NULL, 1),
  (54, 14, 5, 10, NULL, 1),
  (55, 14, 6, 4, NULL, 1),
  (56, 15, 1, 6, NULL, 1),
  (57, 15, 2, 18, NULL, 1),
  (58, 15, 6, 4, NULL, 1),
  (59, 16, 1, 6, NULL, 1),
  (60, 16, 2, 13, NULL, 1),
  (61, 16, 3, 14, NULL, 1),
  (62, 16, 3, 12, NULL, 2),
  (63, 16, 3, 9, 4, 3),
  (64, 16, 4, 3, NULL, 1),
  (65, 16, 5, 16, NULL, 1),
  (66, 16, 5, 11, NULL, 2),
  (67, 16, 6, 15, NULL, 1),
  (68, 16, 7, 2, NULL, 1),
  (69, 17, 1, 6, NULL, 1),
  (70, 17, 2, 9, 3, 1),
  (71, 17, 3, 2, NULL, 1),
  (72, 17, 3, 2, 5, 2),
  (73, 17, 4, 3, NULL, 1),
  (74, 17, 5, 11, NULL, 1),
  (75, 17, 6, 4, NULL, 1),
  (76, 17, 7, 2, NULL, 1),
  (77, 18, 1, 6, NULL, 1),
  (78, 18, 2, 8, NULL, 1),
  (79, 18, 3, 2, NULL, 1),
  (80, 18, 3, 2, 5, 2),
  (81, 18, 5, 11, NULL, 1),
  (82, 18, 6, 4, NULL, 1),
  (83, 18, 7, 1, NULL, 1),
  (84, 19, 1, 6, NULL, 1),
  (85, 19, 3, 12, NULL, 1),
  (86, 19, 3, 9, 4, 2),
  (87, 19, 6, 4, NULL, 1),
  (88, 19, 7, 2, NULL, 1),
  (89, 19, 7, 2, NULL, 2),
  (90, 20, 1, 6, NULL, 1),
  (91, 20, 3, 2, NULL, 1),
  (92, 20, 6, 4, NULL, 1),
  (93, 20, 7, 2, NULL, 1),
  (94, 21, 1, 6, NULL, 1),
  (95, 21, 2, 18, NULL, 1),
  (96, 21, 3, 14, NULL, 1),
  (97, 21, 5, 16, NULL, 1),
  (98, 21, 6, 15, NULL, 1),
  (99, 21, 7, 2, NULL, 1),
  (100, 22, 1, 6, NULL, 1),
  (101, 22, 2, 18, NULL, 1),
  (102, 22, 3, 14, NULL, 1),
  (103, 22, 6, 15, NULL, 1),
  (104, 22, 7, 2, NULL, 1),
  (105, 23, 1, 6, NULL, 1),
  (106, 23, 3, 19, NULL, 1),
  (107, 23, 6, 4, NULL, 1),
  (108, 23, 7, 2, NULL, 1),
  (109, 24, 1, 6, NULL, 1),
  (110, 24, 2, 18, NULL, 1),
  (111, 24, 6, 4, NULL, 1),
  (112, 24, 7, 2, NULL, 1),
  (113, 25, 1, 6, NULL, 1),
  (114, 25, 2, 18, NULL, 1),
  (115, 25, 6, 15, NULL, 1),
  (116, 25, 7, 2, NULL, 1),
  (117, 26, 1, 6, NULL, 1),
  (118, 26, 2, 18, NULL, 1),
  (119, 26, 3, 2, NULL, 1),
  (120, 26, 6, 4, NULL, 1),
  (121, 27, 1, 6, NULL, 1),
  (122, 27, 2, 18, NULL, 1),
  (123, 27, 3, 2, NULL, 1),
  (124, 27, 6, 4, NULL, 1),
  (125, 27, 7, 2, 5, 1),
  (126, 28, 1, 6, NULL, 1),
  (127, 28, 3, 2, NULL, 1),
  (128, 28, 6, 4, NULL, 1);

INSERT INTO cms_slot_fill (id, placement_id, slot_id, source, config) VALUES
  (1, 1, 14, 'text', '{"text": "Discover the beauty of Indian classical dance"}'),
  (2, 1, 15, 'text', '{"text": "Learn from celebrated gurus, wherever you are in the world."}'),
  (3, 1, 17, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (4, 1, 18, 'text', '{"label": "Watch a free lesson", "url": "/free", "style": "ghost"}'),
  (5, 2, 19, 'text', '{"text": "The living tradition of Indian classical dance"}'),
  (6, 2, 20, 'text', '{"text": "NatyaSutra is the e-learning platform for Indian classical dance and culture. Learn from celebrated masters and join a global community of students across more than 70 countries."}'),
  (7, 3, 28, 'text', '{"text": "Explore dance forms"}'),
  (8, 3, 29, 'query', '{"subject": "dance_form", "area": "dance", "sort": "display_order", "limit": 6}'),
  (9, 4, 1, 'text', '{"text": "Learn from the best"}'),
  (10, 4, 2, 'query', '{"subject": "guru", "contributor_type": "guru", "sort": "display_order", "limit": 6}'),
  (11, 4, 30, 'text', '{"label": "All gurus", "url": "/gurus", "style": "ghost"}'),
  (12, 5, 1, 'text', '{"text": "Featured dance classes"}'),
  (13, 5, 2, 'query', '{"subject": "class", "area": "dance", "format": "class", "sort": "popular", "limit": 6}'),
  (14, 5, 30, 'text', '{"label": "All classes", "url": "/dance-classes", "style": "ghost"}'),
  (15, 6, 31, 'text', '{"text": "Where to begin"}'),
  (16, 6, 32, 'recommend', '{"subject": "class", "area": "dance", "sort": "popular", "limit": 6}'),
  (17, 7, 42, 'text', '{"text": "Stories from our students"}'),
  (18, 7, 23, 'query', '{"subject": "review", "sort": "rating", "limit": 6}'),
  (19, 8, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (20, 8, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (21, 8, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (22, 8, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (23, 9, 34, 'text', '{"text": "Live with our gurus"}'),
  (24, 9, 35, 'text', '{"text": "Upcoming workshops and masterclasses"}'),
  (25, 9, 38, 'text', '{"label": "See workshops", "url": "/workshops", "style": "inline"}'),
  (26, 9, 39, 'query', '{"subject": "class", "format": "workshop", "sort": "starts_soon", "limit": 1}'),
  (27, 10, 1, 'text', '{"text": "Performances from our archives"}'),
  (28, 10, 2, 'query', '{"subject": "video", "sort": "popular", "limit": 8}'),
  (29, 10, 30, 'text', '{"label": "Video gallery", "url": "/video-gallery", "style": "ghost"}'),
  (30, 11, 1, 'text', '{"text": "News and updates"}'),
  (31, 11, 2, 'query', '{"subject": "article", "article_type": "latest_update", "sort": "newest", "limit": 3}'),
  (32, 11, 30, 'text', '{"label": "All news", "url": "/latest", "style": "ghost"}'),
  (33, 12, 14, 'text', '{"text": "Dance classes"}'),
  (34, 12, 15, 'text', '{"text": "Classes in every classical form, from your first lesson to the stage."}'),
  (35, 12, 17, 'text', '{"label": "Browse below", "url": "#listing", "style": "ghost"}'),
  (36, 13, 54, 'text', '{"text": "Dance classes"}'),
  (37, 13, 55, 'query', '{"subject": "class", "area": "dance", "format": "class", "sort": "popular", "limit": 24, "facets": ["category", "level", "contributor", "cost"]}'),
  (38, 14, 42, 'text', '{"text": "Stories from our students"}'),
  (39, 14, 23, 'query', '{"subject": "review", "sort": "rating", "limit": 6}'),
  (40, 15, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (41, 15, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (42, 15, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (43, 15, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (44, 16, 14, 'text', '{"text": "Beyond Dance"}'),
  (45, 16, 15, 'text', '{"text": "Series on the music, literature and culture around the dance."}'),
  (46, 16, 17, 'text', '{"label": "Browse below", "url": "#listing", "style": "ghost"}'),
  (47, 17, 54, 'text', '{"text": "Beyond Dance"}'),
  (48, 17, 55, 'query', '{"subject": "class", "area": "culture", "sort": "popular", "limit": 24, "facets": ["category", "contributor", "cost"]}'),
  (49, 18, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (50, 18, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (51, 18, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (52, 18, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (53, 19, 14, 'text', '{"text": "Workshops and webinars"}'),
  (54, 19, 15, 'text', '{"text": "Learn live with our gurus, online or in person."}'),
  (55, 19, 17, 'text', '{"label": "Browse below", "url": "#listing", "style": "ghost"}'),
  (56, 20, 54, 'text', '{"text": "Workshops"}'),
  (57, 20, 55, 'query', '{"subject": "class", "format": "workshop", "sort": "starts_soon", "limit": 24, "facets": ["format", "area", "category"]}'),
  (58, 21, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (59, 21, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (60, 21, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (61, 21, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (62, 22, 14, 'text', '{"text": "Free lessons"}'),
  (63, 22, 15, 'text', '{"text": "Start learning today, at no cost."}'),
  (64, 22, 17, 'text', '{"label": "Browse below", "url": "#listing", "style": "ghost"}'),
  (65, 23, 54, 'text', '{"text": "Free"}'),
  (66, 23, 55, 'query', '{"subject": "playlist", "sort": "newest", "limit": 24, "facets": ["category", "contributor"]}'),
  (67, 24, 1, 'text', '{"text": "Free videos"}'),
  (68, 24, 2, 'query', '{"subject": "video", "cost": "free", "sort": "newest", "limit": 8}'),
  (69, 25, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (70, 25, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (71, 25, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (72, 25, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (73, 26, 14, 'text', '{"text": "Music"}'),
  (74, 26, 15, 'text', '{"text": "Albums by our artists, and classes in classical music."}'),
  (75, 26, 17, 'text', '{"label": "Browse below", "url": "#listing", "style": "ghost"}'),
  (76, 27, 54, 'text', '{"text": "Music"}'),
  (77, 27, 55, 'query', '{"subject": "album", "sort": "newest", "limit": 24, "facets": ["category", "contributor", "cost"]}'),
  (78, 28, 1, 'text', '{"text": "Music classes"}'),
  (79, 28, 2, 'query', '{"subject": "class", "area": "music", "sort": "popular", "limit": 6}'),
  (80, 29, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (81, 29, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (82, 29, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (83, 29, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (84, 30, 14, 'text', '{"text": "Our gurus"}'),
  (85, 30, 15, 'text', '{"text": "Learn from celebrated masters of the classical tradition."}'),
  (86, 30, 17, 'text', '{"label": "Browse below", "url": "#listing", "style": "ghost"}'),
  (87, 31, 54, 'text', '{"text": "Gurus"}'),
  (88, 31, 55, 'query', '{"subject": "guru", "contributor_type": "guru", "sort": "display_order", "limit": 48, "facets": ["category"]}'),
  (89, 32, 42, 'text', '{"text": "Stories from our students"}'),
  (90, 32, 23, 'query', '{"subject": "review", "sort": "rating", "limit": 6}'),
  (91, 33, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (92, 33, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (93, 33, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (94, 33, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (95, 34, 14, 'text', '{"text": "Shop"}'),
  (96, 34, 15, 'text', '{"text": "Costumes, books and music for your practice."}'),
  (97, 34, 17, 'text', '{"label": "Browse below", "url": "#listing", "style": "ghost"}'),
  (98, 35, 54, 'text', '{"text": "Shop"}'),
  (99, 35, 55, 'query', '{"subject": "product", "sort": "display_order", "limit": 24, "facets": ["category"]}'),
  (100, 36, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (101, 36, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (102, 36, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (103, 36, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (104, 37, 14, 'text', '{"text": "Latest"}'),
  (105, 37, 15, 'text', '{"text": "News, updates and the press on NatyaSutra."}'),
  (106, 37, 17, 'text', '{"label": "Browse below", "url": "#listing", "style": "ghost"}'),
  (107, 38, 54, 'text', '{"text": "Latest"}'),
  (108, 38, 55, 'query', '{"subject": "article", "sort": "newest", "limit": 24, "facets": ["article_type", "category"]}'),
  (109, 39, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (110, 39, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (111, 39, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (112, 39, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (113, 40, 14, 'text', '{"text": "Photo gallery"}'),
  (114, 40, 15, 'text', '{"text": "Moments from performances, classes and festivals."}'),
  (115, 40, 17, 'text', '{"label": "Browse below", "url": "#listing", "style": "ghost"}'),
  (116, 41, 54, 'text', '{"text": "Photo gallery"}'),
  (117, 41, 55, 'query', '{"subject": "gallery", "gallery_kind": "photo", "sort": "display_order", "limit": 48}'),
  (118, 42, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (119, 42, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (120, 42, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (121, 42, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (122, 43, 14, 'text', '{"text": "Video gallery"}'),
  (123, 43, 15, 'text', '{"text": "Performances and talks from our archives."}'),
  (124, 43, 17, 'text', '{"label": "Browse below", "url": "#listing", "style": "ghost"}'),
  (125, 44, 54, 'text', '{"text": "Video gallery"}'),
  (126, 44, 55, 'query', '{"subject": "gallery", "gallery_kind": "video", "sort": "display_order", "limit": 48}'),
  (127, 45, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (128, 45, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (129, 45, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (130, 45, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (131, 46, 14, 'text', '{"text": "Search"}'),
  (132, 46, 15, 'text', '{"text": "Classes, gurus, videos, music and more."}'),
  (133, 46, 17, 'text', '{"label": "Browse below", "url": "#listing", "style": "ghost"}'),
  (134, 47, 54, 'text', '{"text": "Search"}'),
  (135, 47, 55, 'query', '{"subject": "any", "search": true, "sort": "relevance", "limit": 48}'),
  (136, 48, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (137, 48, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (138, 48, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (139, 48, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (140, 49, 14, 'text', '{"text": "Mudras"}'),
  (141, 49, 15, 'text', '{"text": "The hand gestures of Indian classical dance, as the Abhinaya Darpana describes them."}'),
  (142, 49, 17, 'text', '{"label": "Start with Pataka", "url": "/mudra/pataka", "style": "ghost"}'),
  (143, 50, 1, 'text', '{"text": "The two groups of mudras"}'),
  (144, 50, 2, 'query', '{"subject": "mudra_group", "sort": "display_order", "limit": 6}'),
  (145, 51, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (146, 51, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (147, 51, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (148, 51, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (149, 52, 14, 'text', '{"text": "About NatyaSutra"}'),
  (150, 52, 15, 'text', '{"text": "The e-learning platform for Indian classical dance and culture."}'),
  (151, 52, 17, 'text', '{"label": "Meet our gurus", "url": "/gurus", "style": "ghost"}'),
  (152, 53, 19, 'text', '{"text": "A digital gurukul"}'),
  (153, 53, 20, 'text', '{"text": "NatyaSutra brings the guru and the student together online. Learn from celebrated masters and join a global community of students across more than 70 countries."}'),
  (154, 54, 40, 'text', '{"text": "A student''s story"}'),
  (155, 54, 41, 'query', '{"subject": "review", "sort": "rating", "limit": 1}'),
  (156, 55, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (157, 55, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (158, 55, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (159, 55, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (160, 56, 14, 'text', '{"text": "Contact us"}'),
  (161, 56, 15, 'text', '{"text": "We are happy to help with classes, payments and access."}'),
  (162, 56, 17, 'text', '{"label": "Call +91 94464 06749", "url": "tel:+919446406749", "style": "primary"}'),
  (163, 57, 56, 'text', '{"text": "How to reach us"}'),
  (164, 57, 57, 'text', '{"text": "Phone: +91 94464 06749\\nEmail: support@natyasutraonline.com"}'),
  (165, 58, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (166, 58, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (167, 58, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (168, 58, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (169, 59, 14, 'entity', '{"field": "title"}'),
  (170, 59, 15, 'entity', '{"field": "short_description"}'),
  (171, 59, 16, 'entity', '{"field": "banner"}'),
  (172, 59, 17, 'text', '{"label": "Enrol now", "url": "#enrol", "style": "primary"}'),
  (173, 59, 18, 'text', '{"label": "Watch the preview", "url": "#preview", "style": "ghost"}'),
  (174, 60, 43, 'text', '{"text": "About this class"}'),
  (175, 60, 44, 'entity', '{"field": "what_you_learn"}'),
  (176, 60, 45, 'entity', '{"field": "who_its_for"}'),
  (177, 60, 46, 'entity', '{"field": "includes"}'),
  (178, 61, 48, 'text', '{"text": "Lessons"}'),
  (179, 61, 49, 'entity', '{"field": "parts"}'),
  (180, 62, 24, 'entity', '{"field": "trailer"}'),
  (181, 62, 25, 'entity', '{"field": "title"}'),
  (182, 62, 26, 'entity', '{"field": "short_description"}'),
  (183, 63, 9, 'entity', '{"field": "guru_photo"}'),
  (184, 63, 10, 'entity', '{"field": "guru_name"}'),
  (185, 63, 11, 'entity', '{"field": "guru_dance_forms"}'),
  (186, 63, 12, 'entity', '{"field": "guru_bio_short"}'),
  (187, 63, 13, 'entity', '{"field": "guru_link"}'),
  (188, 64, 31, 'text', '{"text": "Students who took this also liked"}'),
  (189, 64, 32, 'recommend', '{"subject": "class", "category": "{subject}", "exclude_subject": true, "sort": "popular", "limit": 6}'),
  (190, 65, 53, 'entity', '{"field": "self"}'),
  (191, 66, 42, 'text', '{"text": "What students say"}'),
  (192, 66, 23, 'query', '{"subject": "review", "item": "{subject}", "sort": "newest", "limit": 6}'),
  (193, 67, 50, 'text', '{"text": "Enrol in this class"}'),
  (194, 67, 51, 'entity', '{"field": "self"}'),
  (195, 67, 52, 'entity', '{"field": "buy_link"}'),
  (196, 68, 1, 'text', '{"text": "Related classes"}'),
  (197, 68, 2, 'query', '{"subject": "class", "category": "{subject}", "exclude_subject": true, "sort": "popular", "limit": 6}'),
  (198, 69, 14, 'entity', '{"field": "name"}'),
  (199, 69, 15, 'entity', '{"field": "dance_forms"}'),
  (200, 69, 16, 'entity', '{"field": "cover"}'),
  (201, 69, 17, 'entity', '{"field": "classes_link"}'),
  (202, 70, 9, 'entity', '{"field": "photo"}'),
  (203, 70, 10, 'entity', '{"field": "name"}'),
  (204, 70, 11, 'entity', '{"field": "dance_forms"}'),
  (205, 70, 12, 'entity', '{"field": "short_description"}'),
  (206, 70, 13, 'entity', '{"field": "classes_link"}'),
  (207, 71, 1, 'text', '{"text": "Classes"}'),
  (208, 71, 2, 'query', '{"subject": "class", "contributor": "{subject}", "sort": "display_order", "limit": 12}'),
  (209, 72, 1, 'text', '{"text": "Media"}'),
  (210, 72, 2, 'query', '{"subject": "video", "contributor": "{subject}", "sort": "newest", "limit": 8}'),
  (211, 73, 31, 'text', '{"text": "A good place to start"}'),
  (212, 73, 32, 'recommend', '{"subject": "class", "contributor": "{subject}", "sort": "popular", "limit": 3}'),
  (213, 74, 42, 'text', '{"text": "What students say"}'),
  (214, 74, 23, 'query', '{"subject": "review", "contributor": "{subject}", "sort": "rating", "limit": 6}'),
  (215, 75, 5, 'text', '{"text": "Begin learning with your guru"}'),
  (216, 75, 7, 'entity', '{"field": "classes_link"}'),
  (217, 76, 1, 'text', '{"text": "Other gurus you might like"}'),
  (218, 76, 2, 'query', '{"subject": "guru", "contributor_type": "guru", "exclude_subject": true, "sort": "popular", "limit": 6}'),
  (219, 77, 14, 'entity', '{"field": "title"}'),
  (220, 77, 15, 'entity', '{"field": "short_description"}'),
  (221, 77, 16, 'entity', '{"field": "banner"}'),
  (222, 77, 17, 'text', '{"label": "See the classes", "url": "#classes", "style": "primary"}'),
  (223, 78, 19, 'entity', '{"field": "title"}'),
  (224, 78, 20, 'entity', '{"field": "body"}'),
  (225, 78, 21, 'entity', '{"field": "cover"}'),
  (226, 78, 22, 'entity', '{"field": "quote"}'),
  (227, 79, 1, 'text', '{"text": "Classes"}'),
  (228, 79, 2, 'query', '{"subject": "class", "category": "{subject}", "sort": "popular", "limit": 12}'),
  (229, 80, 1, 'text', '{"text": "Gurus"}'),
  (230, 80, 2, 'query', '{"subject": "guru", "category": "{subject}", "sort": "display_order", "limit": 8}'),
  (231, 81, 42, 'text', '{"text": "What students say"}'),
  (232, 81, 23, 'query', '{"subject": "review", "category": "{subject}", "sort": "rating", "limit": 6}'),
  (233, 82, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (234, 82, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (235, 82, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (236, 82, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (237, 83, 28, 'text', '{"text": "Other dance forms"}'),
  (238, 83, 29, 'query', '{"subject": "dance_form", "area": "dance", "exclude_subject": true, "sort": "display_order", "limit": 6}'),
  (239, 84, 14, 'entity', '{"field": "title"}'),
  (240, 84, 15, 'entity', '{"field": "short_description"}'),
  (241, 84, 16, 'entity', '{"field": "cover"}'),
  (242, 84, 17, 'text', '{"label": "Watch now", "url": "#watch", "style": "primary"}'),
  (243, 85, 24, 'entity', '{"field": "video"}'),
  (244, 85, 25, 'entity', '{"field": "title"}'),
  (245, 85, 26, 'entity', '{"field": "short_description"}'),
  (246, 86, 9, 'entity', '{"field": "guru_photo"}'),
  (247, 86, 10, 'entity', '{"field": "guru_name"}'),
  (248, 86, 11, 'entity', '{"field": "guru_dance_forms"}'),
  (249, 86, 12, 'entity', '{"field": "guru_bio_short"}'),
  (250, 86, 13, 'entity', '{"field": "guru_link"}'),
  (251, 87, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (252, 87, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (253, 87, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (254, 87, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (255, 88, 1, 'text', '{"text": "More videos"}'),
  (256, 88, 2, 'query', '{"subject": "video", "contributor": "{subject}", "exclude_subject": true, "sort": "newest", "limit": 6}'),
  (257, 89, 1, 'text', '{"text": "Classes to take you further"}'),
  (258, 89, 2, 'query', '{"subject": "class", "category": "{subject}", "sort": "popular", "limit": 6}'),
  (259, 90, 14, 'entity', '{"field": "title"}'),
  (260, 90, 15, 'entity', '{"field": "short_description"}'),
  (261, 90, 16, 'entity', '{"field": "cover"}'),
  (262, 90, 17, 'text', '{"label": "Start watching", "url": "#videos", "style": "primary"}'),
  (263, 91, 1, 'text', '{"text": "Videos in this series"}'),
  (264, 91, 2, 'entity', '{"field": "videos"}'),
  (265, 92, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (266, 92, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (267, 92, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (268, 92, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (269, 93, 1, 'text', '{"text": "More free series"}'),
  (270, 93, 2, 'query', '{"subject": "playlist", "exclude_subject": true, "sort": "newest", "limit": 6}'),
  (271, 94, 14, 'entity', '{"field": "title"}'),
  (272, 94, 15, 'entity', '{"field": "short_description"}'),
  (273, 94, 16, 'entity', '{"field": "cover"}'),
  (274, 94, 17, 'text', '{"label": "Listen", "url": "#tracks", "style": "primary"}'),
  (275, 95, 57, 'entity', '{"field": "body"}'),
  (276, 96, 48, 'text', '{"text": "Tracks"}'),
  (277, 96, 49, 'entity', '{"field": "parts"}'),
  (278, 97, 53, 'entity', '{"field": "self"}'),
  (279, 98, 50, 'text', '{"text": "Buy this album"}'),
  (280, 98, 51, 'entity', '{"field": "self"}'),
  (281, 98, 52, 'entity', '{"field": "buy_link"}'),
  (282, 99, 1, 'text', '{"text": "More music"}'),
  (283, 99, 2, 'query', '{"subject": "album", "exclude_subject": true, "sort": "popular", "limit": 6}'),
  (284, 100, 14, 'entity', '{"field": "title"}'),
  (285, 100, 15, 'entity', '{"field": "short_description"}'),
  (286, 100, 16, 'entity', '{"field": "banner"}'),
  (287, 100, 17, 'text', '{"label": "See what is inside", "url": "#parts", "style": "primary"}'),
  (288, 101, 57, 'entity', '{"field": "body"}'),
  (289, 102, 48, 'text', '{"text": "Inside"}'),
  (290, 102, 49, 'entity', '{"field": "parts"}'),
  (291, 103, 51, 'entity', '{"field": "self"}'),
  (292, 103, 52, 'entity', '{"field": "buy_link"}'),
  (293, 104, 1, 'text', '{"text": "Related classes"}'),
  (294, 104, 2, 'query', '{"subject": "class", "category": "{subject}", "sort": "popular", "limit": 6}'),
  (295, 105, 14, 'entity', '{"field": "title"}'),
  (296, 105, 15, 'entity', '{"field": "short_description"}'),
  (297, 105, 16, 'entity', '{"field": "cover"}'),
  (298, 105, 17, 'text', '{"label": "View the gallery", "url": "#gallery", "style": "primary"}'),
  (299, 106, 60, 'entity', '{"field": "media"}'),
  (300, 107, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (301, 107, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (302, 107, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (303, 107, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (304, 108, 1, 'text', '{"text": "More from the gallery"}'),
  (305, 108, 2, 'query', '{"subject": "gallery", "exclude_subject": true, "sort": "display_order", "limit": 6}'),
  (306, 109, 14, 'entity', '{"field": "title"}'),
  (307, 109, 15, 'entity', '{"field": "short_description"}'),
  (308, 109, 16, 'entity', '{"field": "cover"}'),
  (309, 109, 17, 'text', '{"label": "More news", "url": "/latest", "style": "ghost"}'),
  (310, 110, 57, 'entity', '{"field": "body"}'),
  (311, 111, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (312, 111, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (313, 111, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (314, 111, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (315, 112, 1, 'text', '{"text": "More news"}'),
  (316, 112, 2, 'query', '{"subject": "article", "exclude_subject": true, "sort": "newest", "limit": 3}'),
  (317, 113, 14, 'entity', '{"field": "title"}'),
  (318, 113, 15, 'entity', '{"field": "short_description"}'),
  (319, 113, 16, 'entity', '{"field": "cover"}'),
  (320, 113, 17, 'text', '{"label": "Buy now", "url": "#buy", "style": "primary"}'),
  (321, 114, 57, 'entity', '{"field": "body"}'),
  (322, 115, 51, 'entity', '{"field": "self"}'),
  (323, 115, 52, 'entity', '{"field": "buy_link"}'),
  (324, 116, 1, 'text', '{"text": "More from the shop"}'),
  (325, 116, 2, 'query', '{"subject": "product", "exclude_subject": true, "sort": "display_order", "limit": 6}'),
  (326, 117, 14, 'entity', '{"field": "title"}'),
  (327, 117, 15, 'entity', '{"field": "short_description"}'),
  (328, 117, 16, 'entity', '{"field": "banner"}'),
  (329, 117, 17, 'text', '{"label": "Read", "url": "#text", "style": "ghost"}'),
  (330, 118, 57, 'entity', '{"field": "body"}'),
  (331, 119, 1, 'text', '{"text": "Read on"}'),
  (332, 119, 2, 'entity', '{"field": "children"}'),
  (333, 120, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (334, 120, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (335, 120, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (336, 120, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (337, 121, 14, 'entity', '{"field": "title"}'),
  (338, 121, 15, 'entity', '{"field": "meaning"}'),
  (339, 121, 16, 'entity', '{"field": "cover"}'),
  (340, 121, 17, 'entity', '{"field": "group_link"}'),
  (341, 122, 57, 'entity', '{"field": "body"}'),
  (342, 122, 58, 'entity', '{"field": "cover"}'),
  (343, 123, 1, 'text', '{"text": "More mudras in this group"}'),
  (344, 123, 2, 'query', '{"subject": "mudra", "mudra_group": "{subject}", "exclude_subject": true, "sort": "display_order", "limit": 12}'),
  (345, 124, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (346, 124, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (347, 124, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (348, 124, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}'),
  (349, 125, 1, 'text', '{"text": "Photo gallery"}'),
  (350, 125, 2, 'query', '{"subject": "gallery", "gallery_kind": "photo", "sort": "display_order", "limit": 6}'),
  (351, 126, 14, 'entity', '{"field": "title"}'),
  (352, 126, 15, 'entity', '{"field": "short_description"}'),
  (353, 126, 16, 'entity', '{"field": "cover"}'),
  (354, 126, 17, 'text', '{"label": "All mudras", "url": "/mudras", "style": "ghost"}'),
  (355, 127, 1, 'text', '{"text": "The mudras"}'),
  (356, 127, 2, 'query', '{"subject": "mudra", "mudra_group": "{subject}", "sort": "display_order", "limit": 12}'),
  (357, 128, 5, 'text', '{"text": "Begin your dance journey today"}'),
  (358, 128, 6, 'text', '{"text": "Join students from more than 70 countries learning from celebrated gurus."}'),
  (359, 128, 7, 'text', '{"label": "Explore classes", "url": "/dance-classes", "style": "primary"}'),
  (360, 128, 33, 'text', '{"label": "Join now", "url": "/sign-up", "style": "inline"}');
