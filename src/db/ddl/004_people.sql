-- 004_people.sql: phase 1. Reference lists and the people behind accounts and contributors.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
-- Sources: legacy tb_countries, tb_states, tb_marital_status, tb_mobile_country_codes,
--          tb_student, tb_guru_basics, tb_guru_description, tb_guru_social_links,
--          tb_guru_art_forms, tb_guru_bank, tb_student_interested_categories,
--          tb_student_topic_categories.
-- Model: studio/docs/content-model.md (dim_, usr_contributors) and studio/docs/auth-rbac.md.
-- Personal and bank data: see the notes on each table. Bank account numbers are encrypted by the app.

-- ---------- Reference lists ----------

CREATE TABLE dim_countries (
  id           SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  alpha_2      CHAR(2) NOT NULL,                   -- ISO 3166-1, for example IN
  alpha_3      CHAR(3) NULL,
  name         VARCHAR(120) NOT NULL,
  dial_code    VARCHAR(8) NULL,                    -- filled from tb_mobile_country_codes during the load
  is_active    TINYINT(1) NOT NULL DEFAULT 1,
  legacy_table VARCHAR(40) NULL,
  legacy_id    INT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_countries_alpha2 (alpha_2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Legacy tb_states has no country column. country_id is nullable until the load can set it.
CREATE TABLE dim_states (
  id           SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  country_id   SMALLINT UNSIGNED NULL,
  name         VARCHAR(120) NOT NULL,
  is_active    TINYINT(1) NOT NULL DEFAULT 1,
  legacy_table VARCHAR(40) NULL,
  legacy_id    INT UNSIGNED NULL,
  PRIMARY KEY (id),
  KEY ix_states_country (country_id),
  CONSTRAINT fk_states_country FOREIGN KEY (country_id) REFERENCES dim_countries (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_marital_status (
  id           SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code         VARCHAR(60) NOT NULL,
  label        VARCHAR(120) NOT NULL,
  sort_order   SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  is_active    TINYINT(1) NOT NULL DEFAULT 1,
  legacy_table VARCHAR(40) NULL,
  legacy_id    INT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_marital_status_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Customers ----------

-- One profile per customer account. Login fields stay on usr_accounts.
-- Holds personal data: keep access to it under the profile.read permission (auth-rbac.md).
CREATE TABLE usr_profiles (
  account_id          BIGINT UNSIGNED NOT NULL,
  full_name           VARCHAR(255) NULL,
  gender              VARCHAR(30) NULL,             -- legacy value kept as written until profiled
  date_of_birth       DATE NULL,
  marital_status_id   SMALLINT UNSIGNED NULL,
  phone_country_code  VARCHAR(8) NULL,
  phone               VARCHAR(20) NULL,
  address_line        VARCHAR(500) NULL,
  city                VARCHAR(120) NULL,
  country_id          SMALLINT UNSIGNED NULL,
  state_id            SMALLINT UNSIGNED NULL,
  state_text          VARCHAR(120) NULL,            -- legacy free-text state, used when state_id is unknown
  pincode             VARCHAR(12) NULL,
  profile_image_key   VARCHAR(500) NULL,            -- object storage key, not a URL
  legacy_student_id   BIGINT UNSIGNED NULL,
  created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (account_id),
  UNIQUE KEY uq_profiles_legacy_student (legacy_student_id),
  CONSTRAINT fk_profiles_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_profiles_marital FOREIGN KEY (marital_status_id) REFERENCES dim_marital_status (id),
  CONSTRAINT fk_profiles_country FOREIGN KEY (country_id) REFERENCES dim_countries (id),
  CONSTRAINT fk_profiles_state FOREIGN KEY (state_id) REFERENCES dim_states (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Interests and topics a customer picked. link_kind separates the two legacy tables.
CREATE TABLE usr_account_interests (
  account_id    BIGINT UNSIGNED NOT NULL,
  category_id   SMALLINT UNSIGNED NOT NULL,
  link_kind     ENUM('interest','topic') NOT NULL,
  legacy_type   VARCHAR(10) NULL,                   -- legacy "type" column, kept as written
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (account_id, category_id, link_kind),
  KEY ix_interests_category (category_id),
  CONSTRAINT fk_interests_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_interests_category FOREIGN KEY (category_id) REFERENCES dim_category (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Teachers, artists and producers (usr_contributors is in 001_auth.sql) ----------

-- Public and contact details of a contributor. Contact fields are private: show them to
-- the contributor and to admins with the profile.read permission, never on public pages.
CREATE TABLE usr_contributor_profiles (
  contributor_id     BIGINT UNSIGNED NOT NULL,
  short_bio          VARCHAR(500) NULL,
  website            VARCHAR(500) NULL,
  email              VARCHAR(255) NULL,
  mobile             VARCHAR(20) NULL,
  whatsapp           VARCHAR(20) NULL,
  address            VARCHAR(500) NULL,
  profile_image_key  VARCHAR(500) NULL,
  banner_image_key   VARCHAR(500) NULL,
  share_image_key    VARCHAR(500) NULL,
  portfolio_key      VARCHAR(500) NULL,
  updated_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (contributor_id),
  CONSTRAINT fk_contrib_profile FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Longer biography sections, as the legacy description table holds them (sanitised HTML).
CREATE TABLE usr_contributor_descriptions (
  id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contributor_id    BIGINT UNSIGNED NOT NULL,
  title             VARCHAR(255) NULL,
  image_key         VARCHAR(500) NULL,
  html_text         MEDIUMTEXT NOT NULL,
  markdown_text     MEDIUMTEXT NULL,
  is_active         TINYINT(1) NOT NULL DEFAULT 1,
  legacy_id         BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_contrib_desc_legacy (legacy_id),
  KEY ix_contrib_desc_contributor (contributor_id),
  CONSTRAINT fk_contrib_desc_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE usr_contributor_social_links (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contributor_id  BIGINT UNSIGNED NOT NULL,
  social_type     VARCHAR(40) NOT NULL,             -- for example youtube, instagram
  url             VARCHAR(500) NOT NULL,
  is_active       TINYINT(1) NOT NULL DEFAULT 1,
  legacy_id       BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_contrib_social_legacy (legacy_id),
  KEY ix_contrib_social_contributor (contributor_id),
  CONSTRAINT fk_contrib_social_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Which dance forms a contributor teaches, with the profile picture and video for each.
CREATE TABLE usr_contributor_categories (
  contributor_id       BIGINT UNSIGNED NOT NULL,
  category_id          SMALLINT UNSIGNED NOT NULL,
  profile_image_key    VARCHAR(500) NULL,
  profile_video_url    VARCHAR(500) NULL,
  is_active            TINYINT(1) NOT NULL DEFAULT 1,
  legacy_id            BIGINT UNSIGNED NULL,
  PRIMARY KEY (contributor_id, category_id),
  UNIQUE KEY uq_contrib_cat_legacy (legacy_id),
  KEY ix_contrib_cat_category (category_id),
  CONSTRAINT fk_contrib_cat_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_contrib_cat_category FOREIGN KEY (category_id) REFERENCES dim_category (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Bank details for payouts. Sensitive: the app encrypts account_number_enc before storing it,
-- and revealing it needs the bank_details.reveal permission plus a fresh step-up check.
CREATE TABLE usr_bank_accounts (
  id                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contributor_id      BIGINT UNSIGNED NOT NULL,
  holder_name         VARCHAR(255) NOT NULL,
  bank_name           VARCHAR(255) NULL,
  branch_name         VARCHAR(255) NULL,
  ifsc                VARCHAR(20) NULL,
  account_number_enc  VARBINARY(512) NOT NULL,      -- ciphertext, never plain text
  account_last4       CHAR(4) NOT NULL,             -- shown in lists, so staff need not reveal the number
  is_other_artist    TINYINT(1) NOT NULL DEFAULT 0, -- legacy is_other_artist flag
  is_verified         TINYINT(1) NOT NULL DEFAULT 0,
  is_active           TINYINT(1) NOT NULL DEFAULT 1,
  legacy_id           BIGINT UNSIGNED NULL,
  created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_bank_legacy (legacy_id),
  KEY ix_bank_contributor (contributor_id, is_active),
  CONSTRAINT fk_bank_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
