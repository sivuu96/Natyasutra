-- Page builder. Zones, layouts, blocks and their slots for composing pages.
-- Part of the baseline schema written by db/tools/make_baseline.py on 2026-12-11. A note marked (NNN_name.sql) is from that older file, in git under the tag
-- before-squash.

-- A layout is purely visual: grid, spacing and responsive behaviour. It holds no content logic.
CREATE TABLE cms_layout (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(40) NOT NULL,
  name varchar(80) NOT NULL,
  structure varchar(255) DEFAULT NULL,
  grid_spec json DEFAULT NULL,
  responsive_spec json DEFAULT NULL,
  spacing_tokens json DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  PRIMARY KEY (id),
  UNIQUE KEY uq_layout_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- A block is a reusable section with a purpose, a layout and named slots.
-- suited_zones and suited_learning_states are JSON lists, as the composer reads them whole.
-- Columns:
--   suited_zones: zone codes. NULL means not assigned yet
--   suited_learning_states: learning state numbers 1 to 6. NULL means any
--   conversion_weight: 0 informational, 1 direct purchase driver
--   cta_config: text, target and style
CREATE TABLE cms_block (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  slug varchar(60) NOT NULL,
  name varchar(120) NOT NULL,
  purpose varchar(500) DEFAULT NULL,
  layout_id smallint unsigned NOT NULL,
  suited_zones json DEFAULT NULL,
  suited_learning_states json DEFAULT NULL,
  confidence_min decimal(3,2) DEFAULT NULL,
  confidence_max decimal(3,2) DEFAULT NULL,
  conversion_weight decimal(3,2) NOT NULL DEFAULT '0.00',
  cta_config json DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_block_slug (slug),
  KEY ix_block_layout (layout_id),
  CONSTRAINT fk_block_layout FOREIGN KEY (layout_id) REFERENCES cms_layout (id),
  CONSTRAINT ck_block_confidence CHECK (((confidence_min is null) or (confidence_max is null) or (confidence_min <= confidence_max))),
  CONSTRAINT ck_block_weight CHECK ((conversion_weight between 0 and 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- A named place in a block that the composer fills at render time.
-- Columns:
--   slug: headline, media, items ...
--   content_type: programme, video, guru ... for content slots
--   ranking_signal: how the recommendation engine ranks this slot
--   max_length: characters for text, or the item count for arrays
CREATE TABLE cms_block_slot (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  block_id bigint unsigned NOT NULL,
  slug varchar(60) NOT NULL,
  label varchar(120) DEFAULT NULL,
  slot_type enum('text','media','cta','content_ref','content_array') NOT NULL,
  content_type varchar(40) DEFAULT NULL,
  ranking_signal varchar(60) DEFAULT NULL,
  max_length smallint unsigned DEFAULT NULL,
  fallback_value json DEFAULT NULL,
  is_required tinyint(1) NOT NULL DEFAULT '1',
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  PRIMARY KEY (id),
  UNIQUE KEY uq_slot_block_slug (block_id,slug),
  CONSTRAINT fk_slot_block FOREIGN KEY (block_id) REFERENCES cms_block (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- A variant of a block, chosen by confidence band and learning state. Highest priority wins.
CREATE TABLE cms_block_variant (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  block_id bigint unsigned NOT NULL,
  slug varchar(60) NOT NULL,
  label varchar(120) DEFAULT NULL,
  suited_learning_states json DEFAULT NULL,
  confidence_min decimal(3,2) DEFAULT NULL,
  confidence_max decimal(3,2) DEFAULT NULL,
  priority smallint unsigned NOT NULL DEFAULT '100',
  config json DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  PRIMARY KEY (id),
  UNIQUE KEY uq_variant_slug (slug),
  KEY ix_variant_block (block_id,is_active,priority),
  CONSTRAINT fk_variant_block FOREIGN KEY (block_id) REFERENCES cms_block (id),
  CONSTRAINT ck_variant_confidence CHECK (((confidence_min is null) or (confidence_max is null) or (confidence_min <= confidence_max)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Call-to-action styles, soft at low confidence and bold at high confidence.
-- Columns:
--   code: ghost, inline, primary, sticky, floating
--   aggressiveness: 1 softest to 5 boldest
CREATE TABLE cms_cta_style (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(40) NOT NULL,
  label varchar(80) NOT NULL,
  aggressiveness tinyint unsigned NOT NULL,
  confidence_band enum('low','low_medium','medium','high','very_high') NOT NULL,
  confidence_min decimal(3,2) DEFAULT NULL,
  confidence_max decimal(3,2) DEFAULT NULL,
  example_text varchar(160) DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_cta_style_code (code),
  UNIQUE KEY uq_cta_style_level (aggressiveness),
  CONSTRAINT ck_cta_level CHECK ((aggressiveness between 1 and 5))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- The seven zones of the page canvas, from Orient to Continue.
-- Columns:
--   promote_confidence: the zone moves up at or above this confidence
CREATE TABLE cms_zone (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(40) NOT NULL,
  name varchar(80) NOT NULL,
  purpose varchar(255) DEFAULT NULL,
  sort_order smallint unsigned NOT NULL,
  can_skip tinyint(1) NOT NULL DEFAULT '1',
  can_promote tinyint(1) NOT NULL DEFAULT '0',
  promote_confidence decimal(3,2) DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_zone_code (code),
  UNIQUE KEY uq_zone_order (sort_order),
  CONSTRAINT ck_zone_promote CHECK (((can_promote = 0) or (promote_confidence is not null)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
