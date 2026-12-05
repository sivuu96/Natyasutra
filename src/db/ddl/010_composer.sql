-- 010_composer.sql: phase 6. The page composer's building blocks.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
-- Source: NatyaSutra_Architecture.pdf, sections 7 (design system) and 9 (page composer).
-- The legacy tb_banner and tb_pages do not map here: pages became articles (content-model.md),
-- and the one banner row is archived (012_archive.sql).
--
-- The composer does not read configuration tables to pick a page. It scores blocks against the
-- visitor's intent. These tables only describe what exists: zones, layouts, blocks, their slots,
-- their variants and the call-to-action styles. A design team fills them (see 011_composer_seed.sql).

-- The seven zones of the page canvas, from Orient to Continue.
CREATE TABLE cms_zone (
  id                   SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code                 VARCHAR(40) NOT NULL,
  name                 VARCHAR(80) NOT NULL,
  purpose              VARCHAR(255) NULL,
  sort_order           SMALLINT UNSIGNED NOT NULL,
  can_skip             TINYINT(1) NOT NULL DEFAULT 1,
  can_promote          TINYINT(1) NOT NULL DEFAULT 0,
  promote_confidence   DECIMAL(3,2) NULL,             -- the zone moves up at or above this confidence
  PRIMARY KEY (id),
  UNIQUE KEY uq_zone_code (code),
  UNIQUE KEY uq_zone_order (sort_order),
  CONSTRAINT ck_zone_promote CHECK (can_promote = 0 OR promote_confidence IS NOT NULL)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- A layout is purely visual: grid, spacing and responsive behaviour. It holds no content logic.
CREATE TABLE cms_layout (
  id               SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code             VARCHAR(40) NOT NULL,
  name             VARCHAR(80) NOT NULL,
  structure        VARCHAR(255) NULL,
  grid_spec        JSON NULL,
  responsive_spec  JSON NULL,
  spacing_tokens   JSON NULL,
  is_active        TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_layout_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- A block is a reusable section with a purpose, a layout and named slots.
-- suited_zones and suited_learning_states are JSON lists, as the composer reads them whole.
CREATE TABLE cms_block (
  id                      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  slug                    VARCHAR(60) NOT NULL,
  name                    VARCHAR(120) NOT NULL,
  purpose                 VARCHAR(500) NULL,
  layout_id               SMALLINT UNSIGNED NOT NULL,
  suited_zones            JSON NULL,                  -- zone codes. NULL means not assigned yet
  suited_learning_states  JSON NULL,                  -- learning state numbers 1 to 6. NULL means any
  confidence_min          DECIMAL(3,2) NULL,
  confidence_max          DECIMAL(3,2) NULL,
  conversion_weight       DECIMAL(3,2) NOT NULL DEFAULT 0.00,   -- 0 informational, 1 direct purchase driver
  cta_config              JSON NULL,                  -- text, target and style
  is_active               TINYINT(1) NOT NULL DEFAULT 1,
  created_at              DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at              DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_block_slug (slug),
  KEY ix_block_layout (layout_id),
  CONSTRAINT fk_block_layout FOREIGN KEY (layout_id) REFERENCES cms_layout (id),
  CONSTRAINT ck_block_weight CHECK (conversion_weight BETWEEN 0 AND 1),
  CONSTRAINT ck_block_confidence CHECK (confidence_min IS NULL OR confidence_max IS NULL OR confidence_min <= confidence_max)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- A named place in a block that the composer fills at render time.
CREATE TABLE cms_block_slot (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  block_id         BIGINT UNSIGNED NOT NULL,
  slug             VARCHAR(60) NOT NULL,               -- headline, media, items ...
  label            VARCHAR(120) NULL,
  slot_type        ENUM('text','media','cta','content_ref','content_array') NOT NULL,
  content_type     VARCHAR(40) NULL,                   -- programme, video, guru ... for content slots
  ranking_signal   VARCHAR(60) NULL,                   -- how the recommendation engine ranks this slot
  max_length       SMALLINT UNSIGNED NULL,             -- characters for text, or the item count for arrays
  fallback_value   JSON NULL,
  is_required      TINYINT(1) NOT NULL DEFAULT 1,
  sort_order       SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (id),
  UNIQUE KEY uq_slot_block_slug (block_id, slug),
  CONSTRAINT fk_slot_block FOREIGN KEY (block_id) REFERENCES cms_block (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- A variant of a block, chosen by confidence band and learning state. Highest priority wins.
CREATE TABLE cms_block_variant (
  id                      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  block_id                BIGINT UNSIGNED NOT NULL,
  slug                    VARCHAR(60) NOT NULL,
  label                   VARCHAR(120) NULL,
  suited_learning_states  JSON NULL,
  confidence_min          DECIMAL(3,2) NULL,
  confidence_max          DECIMAL(3,2) NULL,
  priority                SMALLINT UNSIGNED NOT NULL DEFAULT 100,
  config                  JSON NULL,
  is_active               TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_variant_slug (slug),
  KEY ix_variant_block (block_id, is_active, priority),
  CONSTRAINT fk_variant_block FOREIGN KEY (block_id) REFERENCES cms_block (id),
  CONSTRAINT ck_variant_confidence CHECK (confidence_min IS NULL OR confidence_max IS NULL OR confidence_min <= confidence_max)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Call-to-action styles, soft at low confidence and bold at high confidence.
CREATE TABLE cms_cta_style (
  id               SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code             VARCHAR(40) NOT NULL,               -- ghost, inline, primary, sticky, floating
  label            VARCHAR(80) NOT NULL,
  aggressiveness   TINYINT UNSIGNED NOT NULL,          -- 1 softest to 5 boldest
  confidence_band  ENUM('low','low_medium','medium','high','very_high') NOT NULL,
  confidence_min   DECIMAL(3,2) NULL,
  confidence_max   DECIMAL(3,2) NULL,
  example_text     VARCHAR(160) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_cta_style_code (code),
  UNIQUE KEY uq_cta_style_level (aggressiveness),
  CONSTRAINT ck_cta_level CHECK (aggressiveness BETWEEN 1 AND 5)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Which block and slot produced a click. The columns in eng_events were created without the keys,
-- because these tables did not exist yet (009_engagement.sql).
ALTER TABLE eng_events
  ADD CONSTRAINT fk_events_block FOREIGN KEY (placement_block_id) REFERENCES cms_block (id),
  ADD CONSTRAINT fk_events_slot FOREIGN KEY (placement_slot_id) REFERENCES cms_block_slot (id);
