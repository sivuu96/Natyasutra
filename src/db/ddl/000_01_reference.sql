-- Reference lists. Fixed lists the rest of the schema points at: art form categories, roles, sections, countries, languages and the visitor-context lists.
-- Part of the baseline schema written by db/tools/make_baseline.py on 2026-12-11. A note marked (NNN_name.sql) is from that older file, in git under the tag
-- before-squash.

CREATE TABLE dim_article_type (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  label varchar(120) NOT NULL,
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_table varchar(40) DEFAULT NULL,
  legacy_id int unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_article_type_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE dim_attribute_key (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  value_type enum('string','number','boolean','date') NOT NULL,
  is_filterable tinyint(1) NOT NULL DEFAULT '0',
  description varchar(500) DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  PRIMARY KEY (id),
  UNIQUE KEY uq_attr_key_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE dim_category (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  domain varchar(30) NOT NULL,
  parent_id smallint unsigned DEFAULT NULL,
  label varchar(120) NOT NULL,
  description varchar(500) DEFAULT NULL,
  slug varchar(190) DEFAULT NULL,
  meta_title varchar(255) DEFAULT NULL,
  meta_description varchar(500) DEFAULT NULL,
  share_image_key varchar(500) DEFAULT NULL,
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_table varchar(40) DEFAULT NULL,
  legacy_id int unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_category_code (code),
  KEY fk_category_parent (parent_id),
  CONSTRAINT fk_category_parent FOREIGN KEY (parent_id) REFERENCES dim_category (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE dim_class_area (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(40) NOT NULL,
  label varchar(80) NOT NULL,
  short_label varchar(40) NOT NULL,
  category_domain varchar(30) NOT NULL,
  category_label varchar(40) NOT NULL DEFAULT 'Category',
  item_noun varchar(40) NOT NULL DEFAULT 'class',
  item_noun_plural varchar(40) NOT NULL DEFAULT 'classes',
  audio_download_after_days smallint unsigned NOT NULL DEFAULT '14',
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  PRIMARY KEY (id),
  UNIQUE KEY uq_class_area_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE dim_contributor_role (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  label varchar(120) NOT NULL,
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  PRIMARY KEY (id),
  UNIQUE KEY uq_contributor_role_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE dim_conversion_trigger (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  name varchar(80) NOT NULL,
  description varchar(255) DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  PRIMARY KEY (id),
  UNIQUE KEY uq_conversion_trigger_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   alpha_2: ISO 3166-1, for example IN
--   dial_code: filled from tb_mobile_country_codes during the load
CREATE TABLE dim_countries (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  alpha_2 char(2) NOT NULL,
  alpha_3 char(3) DEFAULT NULL,
  name varchar(120) NOT NULL,
  dial_code varchar(8) DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_table varchar(40) DEFAULT NULL,
  legacy_id int unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_countries_alpha2 (alpha_2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   code: for example explore-dance
CREATE TABLE dim_experience (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  name varchar(80) NOT NULL,
  user_intent varchar(160) DEFAULT NULL,
  primary_signals varchar(255) DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  PRIMARY KEY (id),
  UNIQUE KEY uq_experience_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- The kinds of belief the intent engine holds, for example experience or dance_form.
-- Columns:
--   allows_multiple: several values at once, each with a probability
CREATE TABLE dim_intent_dimension (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  name varchar(80) NOT NULL,
  allows_multiple tinyint(1) NOT NULL DEFAULT '1',
  example_values varchar(255) DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  PRIMARY KEY (id),
  UNIQUE KEY uq_intent_dimension_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   code: BCP 47: en, ml, hi
CREATE TABLE dim_language (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(10) NOT NULL,
  label varchar(120) NOT NULL,
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_table varchar(40) DEFAULT NULL,
  legacy_id int unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_language_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   state_no: 1 to 6, in order of the learning journey
CREATE TABLE dim_learning_state (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  state_no tinyint unsigned NOT NULL,
  code varchar(60) NOT NULL,
  name varchar(80) NOT NULL,
  user_goal varchar(160) DEFAULT NULL,
  platform_goal varchar(160) DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  PRIMARY KEY (id),
  UNIQUE KEY uq_learning_state_no (state_no),
  UNIQUE KEY uq_learning_state_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- (022_programme_addresses.sql) 022_programme_addresses.sql: art forms and programmes get their own pages in the admin (2026-12-07).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- dim_level  slug: the programme's web address, such as beginners-course or master-class. The old
--            site had a page per programme (tb_level.filename); the address is kept so old links
--            keep working when the public site is built. NULL for a programme with no page yet.
--
-- Art forms need no new column: an art form is a dim_category row (domain 'dance') and its page is
-- the cnt_collection of kind 'category' that points at it.
CREATE TABLE dim_level (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  parent_id smallint unsigned DEFAULT NULL,
  label varchar(120) NOT NULL,
  slug varchar(120) DEFAULT NULL,
  description text,
  meta_title varchar(255) DEFAULT NULL,
  meta_description varchar(500) DEFAULT NULL,
  share_image_key varchar(500) DEFAULT NULL,
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_table varchar(40) DEFAULT NULL,
  legacy_id int unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_level_code (code),
  UNIQUE KEY uq_level_slug (slug),
  KEY fk_level_parent (parent_id),
  CONSTRAINT fk_level_parent FOREIGN KEY (parent_id) REFERENCES dim_level (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE dim_marital_status (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  label varchar(120) NOT NULL,
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_table varchar(40) DEFAULT NULL,
  legacy_id int unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_marital_status_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Where a visit came from, and what the intent engine assumes before the first click.
-- Columns:
--   initial_note: for example profile-driven, which is not an experience
CREATE TABLE dim_referral_source (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  name varchar(120) NOT NULL,
  initial_experience_id smallint unsigned DEFAULT NULL,
  initial_confidence decimal(3,2) DEFAULT NULL,
  initial_note varchar(120) DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  PRIMARY KEY (id),
  UNIQUE KEY uq_referral_source_code (code),
  KEY fk_referral_experience (initial_experience_id),
  CONSTRAINT fk_referral_experience FOREIGN KEY (initial_experience_id) REFERENCES dim_experience (id),
  CONSTRAINT ck_referral_confidence CHECK (((initial_confidence is null) or (initial_confidence between 0 and 1)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE dim_section_type (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  label varchar(120) NOT NULL,
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  PRIMARY KEY (id),
  UNIQUE KEY uq_section_type_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Legacy tb_states has no country column. country_id is nullable until the load can set it.
CREATE TABLE dim_states (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  country_id smallint unsigned DEFAULT NULL,
  name varchar(120) NOT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_table varchar(40) DEFAULT NULL,
  legacy_id int unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  KEY ix_states_country (country_id),
  CONSTRAINT fk_states_country FOREIGN KEY (country_id) REFERENCES dim_countries (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE dim_track_type (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  label varchar(120) NOT NULL,
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_table varchar(40) DEFAULT NULL,
  legacy_id int unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_track_type_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
