-- People. Artists and gurus (contributors), customer profiles and bank accounts.
-- Part of the baseline schema written by db/tools/make_baseline.py on 2026-12-11. A note marked (NNN_name.sql) is from that older file, in git under the tag
-- before-squash.

-- Interests and topics a customer picked. link_kind separates the two legacy tables.
-- Columns:
--   legacy_type: legacy "type" column, kept as written
CREATE TABLE usr_account_interests (
  account_id bigint unsigned NOT NULL,
  category_id smallint unsigned NOT NULL,
  link_kind enum('interest','topic') NOT NULL,
  legacy_type varchar(10) DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (account_id,category_id,link_kind),
  KEY ix_interests_category (category_id),
  CONSTRAINT fk_interests_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_interests_category FOREIGN KEY (category_id) REFERENCES dim_category (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Gurus, artists and producers. Content credits point here (cnt_item_contributor).
-- (027_in_house.sql) 027_in_house.sql: the platform's own production credit (2026-12-08).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- usr_contributors is_in_house: the person is the platform itself, credited as the producer of its own
--                  documentaries, classes and albums. On the old site that was "Invis" (a guru and a
--                  music artist, both id 20), the guru on 25 items, the artist on 10 albums and the
--                  whole guru's share on their split settings, always worked out as 0. Decided by the
--                  business: keep the credits, never owe it money (its share stays with the platform)
--                  and keep it off the site's artists list.
-- (043_artist_delete.sql) Eighth review (2026-12-10).
-- usr_contributors.deleted_at  An artist deleted in the admin: gone from the admin lists and the site, the
--                              row kept with its history. Allowed only for an artist with no earnings,
--                              payouts, bank account or revenue split; their class credits are taken off.
CREATE TABLE usr_contributors (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  contributor_type enum('guru','artist','producer') NOT NULL,
  display_name varchar(255) NOT NULL,
  status enum('active','inactive') NOT NULL DEFAULT 'active',
  profile_status enum('draft','published') NOT NULL DEFAULT 'draft',
  published_from datetime DEFAULT NULL,
  merged_into_id bigint unsigned DEFAULT NULL,
  deleted_at datetime DEFAULT NULL,
  shares_from date DEFAULT NULL,
  is_in_house tinyint(1) NOT NULL DEFAULT '0',
  legacy_table varchar(40) DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_contributors_legacy (legacy_table,legacy_id),
  KEY fk_contributors_merged (merged_into_id),
  CONSTRAINT fk_contributors_merged FOREIGN KEY (merged_into_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Bank details for payouts. Sensitive: the app encrypts account_number_enc before storing it,
-- and revealing it needs the bank_details.reveal permission plus a fresh step-up check.
-- Columns:
--   account_number_enc: ciphertext, never plain text
--   account_last4: shown in lists, so staff need not reveal the number
--   is_other_artist: legacy is_other_artist flag
CREATE TABLE usr_bank_accounts (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  contributor_id bigint unsigned NOT NULL,
  holder_name varchar(255) NOT NULL,
  bank_name varchar(255) DEFAULT NULL,
  branch_name varchar(255) DEFAULT NULL,
  ifsc varchar(20) DEFAULT NULL,
  account_number_enc varbinary(512) NOT NULL,
  account_last4 char(4) NOT NULL,
  is_other_artist tinyint(1) NOT NULL DEFAULT '0',
  is_verified tinyint(1) NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_bank_legacy (legacy_id),
  KEY ix_bank_contributor (contributor_id,is_active),
  CONSTRAINT fk_bank_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE usr_contributor_area (
  contributor_id bigint unsigned NOT NULL,
  area_id smallint unsigned NOT NULL,
  main_category_id smallint unsigned DEFAULT NULL,
  guru_level enum('veteran','contemporary','practitioner') DEFAULT NULL,
  PRIMARY KEY (contributor_id,area_id),
  KEY ix_contrib_area_area (area_id),
  KEY ix_contrib_area_category (main_category_id),
  CONSTRAINT fk_contrib_area_area FOREIGN KEY (area_id) REFERENCES dim_class_area (id),
  CONSTRAINT fk_contrib_area_category FOREIGN KEY (main_category_id) REFERENCES dim_category (id),
  CONSTRAINT fk_contrib_area_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Which dance forms a contributor teaches, with the profile picture and video for each.
CREATE TABLE usr_contributor_categories (
  contributor_id bigint unsigned NOT NULL,
  category_id smallint unsigned NOT NULL,
  profile_image_key varchar(500) DEFAULT NULL,
  profile_video_url varchar(500) DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (contributor_id,category_id),
  UNIQUE KEY uq_contrib_cat_legacy (legacy_id),
  KEY ix_contrib_cat_category (category_id),
  CONSTRAINT fk_contrib_cat_category FOREIGN KEY (category_id) REFERENCES dim_category (id),
  CONSTRAINT fk_contrib_cat_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Longer biography sections, as the legacy description table holds them (sanitised HTML).
CREATE TABLE usr_contributor_descriptions (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  contributor_id bigint unsigned NOT NULL,
  title varchar(255) DEFAULT NULL,
  image_key varchar(500) DEFAULT NULL,
  html_text mediumtext NOT NULL,
  markdown_text mediumtext,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_contrib_desc_legacy (legacy_id),
  KEY ix_contrib_desc_contributor (contributor_id),
  CONSTRAINT fk_contrib_desc_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Links a login account to a contributor record (a guru who can sign in).
CREATE TABLE usr_contributor_links (
  account_id bigint unsigned NOT NULL,
  contributor_id bigint unsigned NOT NULL,
  verified_at datetime DEFAULT NULL,
  PRIMARY KEY (account_id,contributor_id),
  KEY ix_links_contributor (contributor_id),
  CONSTRAINT fk_links_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_links_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Public and contact details of a contributor. Contact fields are private: show them to
-- the contributor and to admins with the profile.read permission, never on public pages.
CREATE TABLE usr_contributor_profiles (
  contributor_id bigint unsigned NOT NULL,
  short_bio varchar(500) DEFAULT NULL,
  meta_title varchar(255) DEFAULT NULL,
  meta_description varchar(500) DEFAULT NULL,
  website varchar(500) DEFAULT NULL,
  email varchar(255) DEFAULT NULL,
  mobile varchar(20) DEFAULT NULL,
  whatsapp varchar(20) DEFAULT NULL,
  address varchar(500) DEFAULT NULL,
  profile_image_key varchar(500) DEFAULT NULL,
  banner_image_key varchar(500) DEFAULT NULL,
  share_image_key varchar(500) DEFAULT NULL,
  portfolio_key varchar(500) DEFAULT NULL,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (contributor_id),
  CONSTRAINT fk_contrib_profile FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   social_type: for example youtube, instagram
CREATE TABLE usr_contributor_social_links (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  contributor_id bigint unsigned NOT NULL,
  social_type varchar(40) NOT NULL,
  url varchar(500) NOT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_contrib_social_legacy (legacy_id),
  KEY ix_contrib_social_contributor (contributor_id),
  CONSTRAINT fk_contrib_social_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- The long-term picture of a person. Updated in batches after each visit is sealed.
-- It can belong to a signed-in account, or to a returning visitor with no account. When the
-- visitor registers, the two merge: account_id is set on the same profile.
-- Columns:
--   typical_visit_hour: 0 to 23, the hour of day they usually visit
--   content_preference: programme, video or article
CREATE TABLE usr_learner_profile (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  account_id bigint unsigned DEFAULT NULL,
  visitor_id bigint unsigned DEFAULT NULL,
  age_range varchar(20) DEFAULT NULL,
  country_id smallint unsigned DEFAULT NULL,
  language_id smallint unsigned DEFAULT NULL,
  for_self_or_child enum('self','child','unknown') NOT NULL DEFAULT 'unknown',
  primary_device enum('desktop','tablet','mobile','unknown') NOT NULL DEFAULT 'unknown',
  typical_visit_hour tinyint unsigned DEFAULT NULL,
  content_preference varchar(40) DEFAULT NULL,
  learning_state_id smallint unsigned DEFAULT NULL,
  visit_count int unsigned NOT NULL DEFAULT '0',
  purchase_count int unsigned NOT NULL DEFAULT '0',
  last_visit_at datetime DEFAULT NULL,
  last_purchase_at datetime DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_learner_profile_account (account_id),
  UNIQUE KEY uq_learner_profile_visitor (visitor_id),
  KEY fk_learner_country (country_id),
  KEY fk_learner_language (language_id),
  KEY fk_learner_state (learning_state_id),
  CONSTRAINT fk_learner_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_learner_country FOREIGN KEY (country_id) REFERENCES dim_countries (id),
  CONSTRAINT fk_learner_language FOREIGN KEY (language_id) REFERENCES dim_language (id),
  CONSTRAINT fk_learner_state FOREIGN KEY (learning_state_id) REFERENCES dim_learning_state (id),
  CONSTRAINT fk_learner_visitor FOREIGN KEY (visitor_id) REFERENCES ctx_visitors (id),
  CONSTRAINT ck_learner_hour CHECK (((typical_visit_hour is null) or (typical_visit_hour <= 23))),
  CONSTRAINT ck_learner_owner CHECK (((account_id is not null) or (visitor_id is not null)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Interest scores per dimension. The composer reads effective_score, which is raw_score
-- times the decay factor, worked out in advance so no formula runs when a page is built.
CREATE TABLE usr_profile_interest (
  profile_id bigint unsigned NOT NULL,
  dimension_id smallint unsigned NOT NULL,
  value varchar(120) NOT NULL,
  raw_score decimal(10,4) NOT NULL DEFAULT '0.0000',
  decay_factor decimal(5,4) NOT NULL DEFAULT '1.0000',
  effective_score decimal(10,4) NOT NULL DEFAULT '0.0000',
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (profile_id,dimension_id,value),
  KEY ix_profile_interest_rank (profile_id,dimension_id,effective_score),
  KEY fk_profile_interest_dimension (dimension_id),
  CONSTRAINT fk_profile_interest_dimension FOREIGN KEY (dimension_id) REFERENCES dim_intent_dimension (id),
  CONSTRAINT fk_profile_interest_profile FOREIGN KEY (profile_id) REFERENCES usr_learner_profile (id),
  CONSTRAINT ck_profile_decay CHECK ((decay_factor between 0 and 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- The journey steps a person has reached. Step slugs are defined in code, not in a table.
-- Columns:
--   journey_step: for example first-lesson
CREATE TABLE usr_profile_journey (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  profile_id bigint unsigned NOT NULL,
  experience_id smallint unsigned NOT NULL,
  journey_step varchar(60) NOT NULL,
  visit_id bigint unsigned DEFAULT NULL,
  reached_at datetime NOT NULL,
  PRIMARY KEY (id),
  KEY ix_profile_journey_profile (profile_id,experience_id,reached_at),
  KEY fk_profile_journey_experience (experience_id),
  KEY fk_profile_journey_visit (visit_id),
  CONSTRAINT fk_profile_journey_experience FOREIGN KEY (experience_id) REFERENCES dim_experience (id),
  CONSTRAINT fk_profile_journey_profile FOREIGN KEY (profile_id) REFERENCES usr_learner_profile (id),
  CONSTRAINT fk_profile_journey_visit FOREIGN KEY (visit_id) REFERENCES ctx_visits (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- One profile per customer account. Login fields stay on usr_accounts.
-- Holds personal data: keep access to it under the profile.read permission (auth-rbac.md).
-- Columns:
--   gender: legacy value kept as written until profiled
--   state_text: legacy free-text state, used when state_id is unknown
--   profile_image_key: object storage key, not a URL
CREATE TABLE usr_profiles (
  account_id bigint unsigned NOT NULL,
  full_name varchar(255) DEFAULT NULL,
  gender varchar(30) DEFAULT NULL,
  date_of_birth date DEFAULT NULL,
  marital_status_id smallint unsigned DEFAULT NULL,
  phone_country_code varchar(8) DEFAULT NULL,
  phone varchar(20) DEFAULT NULL,
  address_line varchar(500) DEFAULT NULL,
  city varchar(120) DEFAULT NULL,
  country_id smallint unsigned DEFAULT NULL,
  state_id smallint unsigned DEFAULT NULL,
  state_text varchar(120) DEFAULT NULL,
  pincode varchar(12) DEFAULT NULL,
  profile_image_key varchar(500) DEFAULT NULL,
  legacy_student_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (account_id),
  UNIQUE KEY uq_profiles_legacy_student (legacy_student_id),
  KEY fk_profiles_marital (marital_status_id),
  KEY fk_profiles_country (country_id),
  KEY fk_profiles_state (state_id),
  CONSTRAINT fk_profiles_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_profiles_country FOREIGN KEY (country_id) REFERENCES dim_countries (id),
  CONSTRAINT fk_profiles_marital FOREIGN KEY (marital_status_id) REFERENCES dim_marital_status (id),
  CONSTRAINT fk_profiles_state FOREIGN KEY (state_id) REFERENCES dim_states (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
