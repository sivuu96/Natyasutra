-- 002_content.sql: content model, dimensions, prices, and content history.
-- Target: MySQL 8.0+, InnoDB, utf8mb4. Source: studio/docs/content-model.md.

-- ---------- Dimensions ----------

CREATE TABLE dim_language (
  id           SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code         VARCHAR(10) NOT NULL,              -- BCP 47: en, ml, hi
  label        VARCHAR(120) NOT NULL,
  sort_order   SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  is_active    TINYINT(1) NOT NULL DEFAULT 1,
  legacy_table VARCHAR(40) NULL,
  legacy_id    INT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_language_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_category (
  id           SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code         VARCHAR(60) NOT NULL,
  domain       ENUM('dance','music','product','theme') NOT NULL,
  parent_id    SMALLINT UNSIGNED NULL,
  label        VARCHAR(120) NOT NULL,
  description  VARCHAR(500) NULL,
  sort_order   SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  is_active    TINYINT(1) NOT NULL DEFAULT 1,
  legacy_table VARCHAR(40) NULL,
  legacy_id    INT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_category_code (code),
  CONSTRAINT fk_category_parent FOREIGN KEY (parent_id) REFERENCES dim_category (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_level (
  id           SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code         VARCHAR(60) NOT NULL,
  parent_id    SMALLINT UNSIGNED NULL,
  label        VARCHAR(120) NOT NULL,
  description  VARCHAR(500) NULL,
  sort_order   SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  is_active    TINYINT(1) NOT NULL DEFAULT 1,
  legacy_table VARCHAR(40) NULL,
  legacy_id    INT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_level_code (code),
  CONSTRAINT fk_level_parent FOREIGN KEY (parent_id) REFERENCES dim_level (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_track_type (
  id           SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code         VARCHAR(60) NOT NULL,
  label        VARCHAR(120) NOT NULL,
  sort_order   SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  is_active    TINYINT(1) NOT NULL DEFAULT 1,
  legacy_table VARCHAR(40) NULL,
  legacy_id    INT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_track_type_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_article_type (
  id           SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code         VARCHAR(60) NOT NULL,
  label        VARCHAR(120) NOT NULL,
  sort_order   SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  is_active    TINYINT(1) NOT NULL DEFAULT 1,
  legacy_table VARCHAR(40) NULL,
  legacy_id    INT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_article_type_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_contributor_role (
  id          SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code        VARCHAR(60) NOT NULL,
  label       VARCHAR(120) NOT NULL,
  sort_order  SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  is_active   TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_contributor_role_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_attribute_key (
  id            SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code          VARCHAR(60) NOT NULL,
  value_type    ENUM('string','number','boolean','date') NOT NULL,
  is_filterable TINYINT(1) NOT NULL DEFAULT 0,
  description   VARCHAR(500) NULL,
  is_active     TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_attr_key_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_section_type (
  id          SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code        VARCHAR(60) NOT NULL,
  label       VARCHAR(120) NOT NULL,
  sort_order  SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  is_active   TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_section_type_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Core ----------

CREATE TABLE cnt_item (
  id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  kind              ENUM('collection','media','article','product') NOT NULL,
  slug              VARCHAR(190) NOT NULL,
  title             VARCHAR(255) NOT NULL,
  short_description VARCHAR(500) NULL,
  status            ENUM('draft','review','published','archived') NOT NULL DEFAULT 'draft',
  visibility        ENUM('public','members','hidden') NOT NULL DEFAULT 'public',
  language_id       SMALLINT UNSIGNED NULL,
  published_from    DATETIME NULL,
  published_to      DATETIME NULL,
  meta_title        VARCHAR(255) NULL,
  meta_description  VARCHAR(500) NULL,
  legacy_table      VARCHAR(40) NULL,
  legacy_id         BIGINT UNSIGNED NULL,
  created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_by        BIGINT UNSIGNED NULL,
  updated_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by        BIGINT UNSIGNED NULL,
  deleted_at        DATETIME NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_item_kind_slug (kind, slug),
  UNIQUE KEY uq_item_legacy (legacy_table, legacy_id),
  KEY ix_item_status (status, visibility, published_from),
  CONSTRAINT fk_item_language FOREIGN KEY (language_id) REFERENCES dim_language (id),
  CONSTRAINT fk_item_created_by FOREIGN KEY (created_by) REFERENCES usr_accounts (id),
  CONSTRAINT fk_item_updated_by FOREIGN KEY (updated_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- collection_item_id is the cnt_item id of the grouping (same id space as every item).
-- trailer_item_id is added after cnt_membership exists, because the two reference each other.
CREATE TABLE cnt_collection (
  item_id          BIGINT UNSIGNED NOT NULL,
  kind             ENUM('programme','album','playlist','gallery','collection','project','category') NOT NULL,
  parent_id        BIGINT UNSIGNED NULL,
  level_id         SMALLINT UNSIGNED NULL,
  starts_at        DATETIME NULL,
  ends_at          DATETIME NULL,
  max_participants SMALLINT UNSIGNED NULL,
  category_id      SMALLINT UNSIGNED NULL,       -- kind = category only
  PRIMARY KEY (item_id),
  UNIQUE KEY uq_collection_category (category_id),
  KEY ix_coll_kind (kind),
  CONSTRAINT fk_coll_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_coll_parent FOREIGN KEY (parent_id) REFERENCES cnt_collection (item_id),
  CONSTRAINT fk_coll_level FOREIGN KEY (level_id) REFERENCES dim_level (id),
  CONSTRAINT fk_coll_category FOREIGN KEY (category_id) REFERENCES dim_category (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE cnt_media (
  item_id          BIGINT UNSIGNED NOT NULL,
  media_type       ENUM('video','track','photo','document','audio') NOT NULL,
  source           ENUM('upload','youtube','vimeo','embed','external') NOT NULL,
  external_ref     VARCHAR(500) NULL,
  storage_key      VARCHAR(500) NULL,
  mime_type        VARCHAR(100) NULL,
  bytes            BIGINT UNSIGNED NULL,
  checksum_sha256  CHAR(64) NULL,
  width            SMALLINT UNSIGNED NULL,
  height           SMALLINT UNSIGNED NULL,
  duration_s       INT UNSIGNED NULL,
  alt_text         VARCHAR(255) NULL,
  track_type_id    SMALLINT UNSIGNED NULL,
  PRIMARY KEY (item_id),
  KEY ix_media_type (media_type),
  KEY ix_media_checksum (checksum_sha256),
  KEY ix_media_track_type (track_type_id),
  CONSTRAINT fk_media_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_media_track_type FOREIGN KEY (track_type_id) REFERENCES dim_track_type (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE cnt_membership (
  collection_item_id BIGINT UNSIGNED NOT NULL,
  item_id            BIGINT UNSIGNED NOT NULL,
  is_preview         TINYINT(1) NOT NULL DEFAULT 0,
  display_order      SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (collection_item_id, item_id),
  KEY ix_member_item (item_id),
  CONSTRAINT fk_mem_coll FOREIGN KEY (collection_item_id) REFERENCES cnt_collection (item_id),
  CONSTRAINT fk_mem_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Hero teaser for a collection. Unique: a video is the hero of at most one collection.
-- The composite key guarantees the hero is a member with is_preview allowed by the application.
ALTER TABLE cnt_collection
  ADD COLUMN trailer_item_id BIGINT UNSIGNED NULL,
  ADD UNIQUE KEY uq_coll_trailer (trailer_item_id),
  ADD CONSTRAINT fk_coll_trailer FOREIGN KEY (item_id, trailer_item_id)
    REFERENCES cnt_membership (collection_item_id, item_id);

CREATE TABLE cnt_article (
  item_id          BIGINT UNSIGNED NOT NULL,
  article_type_id  SMALLINT UNSIGNED NULL,
  source_name      VARCHAR(160) NULL,
  source_url       VARCHAR(500) NULL,
  published_on     DATE NULL,
  read_minutes     SMALLINT UNSIGNED NULL,
  parent_item_id   BIGINT UNSIGNED NULL,
  related_item_id  BIGINT UNSIGNED NULL,
  PRIMARY KEY (item_id),
  KEY ix_article_parent (parent_item_id),
  KEY ix_article_related (related_item_id),
  CONSTRAINT fk_article_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_article_parent FOREIGN KEY (parent_item_id) REFERENCES cnt_article (item_id),
  CONSTRAINT fk_article_related FOREIGN KEY (related_item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_article_type FOREIGN KEY (article_type_id) REFERENCES dim_article_type (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE cnt_content_section (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  item_id          BIGINT UNSIGNED NOT NULL,
  section_type_id  SMALLINT UNSIGNED NOT NULL,
  title            VARCHAR(255) NULL,
  html_text        MEDIUMTEXT NOT NULL,          -- canonical, sanitised on write and on output
  markdown_text    MEDIUMTEXT NULL,              -- derived from html_text
  display_order    SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (id),
  UNIQUE KEY uq_section_position (item_id, section_type_id, display_order),
  CONSTRAINT fk_section_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_section_type FOREIGN KEY (section_type_id) REFERENCES dim_section_type (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE cnt_item_subtitle (
  id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  item_id   BIGINT UNSIGNED NOT NULL,
  position  SMALLINT UNSIGNED NOT NULL,
  text      VARCHAR(255) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_subtitle_position (item_id, position),
  CONSTRAINT fk_subtitle_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Links ----------

CREATE TABLE cnt_item_media (
  item_id       BIGINT UNSIGNED NOT NULL,
  media_id      BIGINT UNSIGNED NOT NULL,
  role          ENUM('cover','thumbnail','share','banner','home','profile','audio') NOT NULL,
  display_order SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (item_id, media_id, role),
  CONSTRAINT fk_im_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_im_media FOREIGN KEY (media_id) REFERENCES cnt_media (item_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE cnt_item_contributor (
  item_id        BIGINT UNSIGNED NOT NULL,
  contributor_id BIGINT UNSIGNED NOT NULL,
  role_id        SMALLINT UNSIGNED NOT NULL,
  display_order  SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (item_id, contributor_id, role_id),
  KEY ix_ic_contributor (contributor_id),
  CONSTRAINT fk_ic_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_ic_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_ic_role FOREIGN KEY (role_id) REFERENCES dim_contributor_role (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE cnt_item_category (
  item_id      BIGINT UNSIGNED NOT NULL,
  category_id  SMALLINT UNSIGNED NOT NULL,
  is_primary   TINYINT(1) NOT NULL DEFAULT 0,
  PRIMARY KEY (item_id, category_id),
  KEY ix_icat_category (category_id),
  CONSTRAINT fk_icat_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_icat_category FOREIGN KEY (category_id) REFERENCES dim_category (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Pricing ----------

CREATE TABLE cnt_price (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  item_id            BIGINT UNSIGNED NOT NULL,
  access_model       ENUM('free','purchase','subscription') NOT NULL,
  price_kind         ENUM('fresh','renewal') NOT NULL DEFAULT 'fresh',
  price_inr          DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  price_usd          DECIMAL(10,2) NULL,
  price_eur          DECIMAL(10,2) NULL,           -- unused until euro is supported
  validity_value     SMALLINT UNSIGNED NULL,
  validity_unit      ENUM('days','months','years','lifetime') NULL,
  renew_before_days  SMALLINT UNSIGNED NULL,
  valid_from         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  valid_to           DATETIME NULL,
  is_active          TINYINT(1) NOT NULL DEFAULT 1,
  legacy_table       VARCHAR(40) NULL,
  legacy_id          BIGINT UNSIGNED NULL,
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_by         BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_price_legacy (legacy_table, legacy_id),
  KEY ix_price_item (item_id, is_active, valid_from),
  CONSTRAINT fk_price_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_price_created_by FOREIGN KEY (created_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Metadata ----------

CREATE TABLE cnt_tag (
  id    INT UNSIGNED NOT NULL AUTO_INCREMENT,
  slug  VARCHAR(80) NOT NULL,
  label VARCHAR(120) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_tag_slug (slug)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE cnt_item_tag (
  item_id BIGINT UNSIGNED NOT NULL,
  tag_id  INT UNSIGNED NOT NULL,
  PRIMARY KEY (item_id, tag_id),
  KEY ix_itag_tag (tag_id),
  CONSTRAINT fk_itag_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_itag_tag FOREIGN KEY (tag_id) REFERENCES cnt_tag (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE cnt_attribute (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  item_id      BIGINT UNSIGNED NOT NULL,
  attr_key_id  SMALLINT UNSIGNED NOT NULL,
  value_str    VARCHAR(255) NULL,
  value_num    DECIMAL(12,2) NULL,
  value_bool   TINYINT(1) NULL,
  value_date   DATE NULL,
  PRIMARY KEY (id),
  KEY ix_attr_str (attr_key_id, value_str),
  KEY ix_attr_num (attr_key_id, value_num),
  KEY ix_attr_item (item_id, attr_key_id),
  CONSTRAINT fk_attr_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_attr_key FOREIGN KEY (attr_key_id) REFERENCES dim_attribute_key (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Read model and history ----------

-- Rebuilt from eng_ events and ratings. Never the source of truth.
CREATE TABLE cnt_item_stats (
  item_id        BIGINT UNSIGNED NOT NULL,
  views_total    INT UNSIGNED NOT NULL DEFAULT 0,
  views_30d      INT UNSIGNED NOT NULL DEFAULT 0,
  clicks_30d     INT UNSIGNED NOT NULL DEFAULT 0,
  purchases_30d  INT UNSIGNED NOT NULL DEFAULT 0,
  ratings_count  INT UNSIGNED NOT NULL DEFAULT 0,
  avg_rating     DECIMAL(3,2) NULL,
  refreshed_at   DATETIME NOT NULL,
  PRIMARY KEY (item_id),
  CONSTRAINT fk_stats_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE log_content_changes (
  id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  item_id           BIGINT UNSIGNED NOT NULL,
  actor_account_id  BIGINT UNSIGNED NOT NULL,
  action            ENUM('create','update','publish','unpublish','archive','delete','restore','migrate') NOT NULL,
  changed_fields    JSON NULL,
  before_json       JSON NULL,
  after_json        JSON NULL,
  created_at        DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  KEY ix_ccl_item (item_id, created_at),
  KEY ix_ccl_actor (actor_account_id, created_at),
  CONSTRAINT fk_ccl_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_ccl_actor FOREIGN KEY (actor_account_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
