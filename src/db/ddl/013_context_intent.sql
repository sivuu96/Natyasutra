-- 013_context_intent.sql: phase 7. Who is visiting, what they seem to want, and what we learn over time.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
-- Sources: NatyaSutra_Architecture.pdf sections 3 to 5, and studio/docs/auth-rbac.md (visitors).
-- There is no legacy data for this phase. The PDF names the tables but not their columns, so the
-- columns are read from its text and are provisional (see studio/docs/open-questions.md).
--
-- Decisions taken from the PDF:
--  - Intent is one visit only (ctx_intent_state, ctx_intent_dimension). Learning state is long-term and lives
--    on the profile, not on intent.
--  - Journey steps are kept in application code, so there is no dim_journey_step table.
--  - The PDF's ctx_signal (raw behavioural events, 22 signal types) is eng_events (009_engagement.sql). The
--    signal types are its event_type values. There is no second signal table.
--  - The PDF's usr_profile is usr_learner_profile here, because usr_profiles (004_people.sql) already holds
--    a customer's personal details.
--  - Raw IP addresses are not stored. A salted hash is kept for abuse checks only.
--  - No Redis: all of this lives in MySQL.

-- ---------- Reference lists ----------

CREATE TABLE dim_learning_state (
  id             SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  state_no       TINYINT UNSIGNED NOT NULL,          -- 1 to 6, in order of the learning journey
  code           VARCHAR(60) NOT NULL,
  name           VARCHAR(80) NOT NULL,
  user_goal      VARCHAR(160) NULL,
  platform_goal  VARCHAR(160) NULL,
  is_active      TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_learning_state_no (state_no),
  UNIQUE KEY uq_learning_state_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_experience (
  id               SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code             VARCHAR(60) NOT NULL,             -- for example explore-dance
  name             VARCHAR(80) NOT NULL,
  user_intent      VARCHAR(160) NULL,
  primary_signals  VARCHAR(255) NULL,
  is_active        TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_experience_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- The kinds of belief the intent engine holds, for example experience or dance_form.
CREATE TABLE dim_intent_dimension (
  id               SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code             VARCHAR(60) NOT NULL,
  name             VARCHAR(80) NOT NULL,
  allows_multiple  TINYINT(1) NOT NULL DEFAULT 1,    -- several values at once, each with a probability
  example_values   VARCHAR(255) NULL,
  is_active        TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_intent_dimension_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dim_conversion_trigger (
  id           SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code         VARCHAR(60) NOT NULL,
  name         VARCHAR(80) NOT NULL,
  description  VARCHAR(255) NULL,
  is_active    TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_conversion_trigger_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Where a visit came from, and what the intent engine assumes before the first click.
CREATE TABLE dim_referral_source (
  id                     SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code                   VARCHAR(60) NOT NULL,
  name                   VARCHAR(120) NOT NULL,
  initial_experience_id  SMALLINT UNSIGNED NULL,
  initial_confidence     DECIMAL(3,2) NULL,
  initial_note           VARCHAR(120) NULL,          -- for example profile-driven, which is not an experience
  is_active              TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_referral_source_code (code),
  CONSTRAINT fk_referral_experience FOREIGN KEY (initial_experience_id) REFERENCES dim_experience (id),
  CONSTRAINT ck_referral_confidence CHECK (initial_confidence IS NULL OR initial_confidence BETWEEN 0 AND 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Visitors and visits ----------

-- A browser, known by a first-party cookie. Linked to an account once the person signs in.
-- Visitor data is kept for 12 months (proposed), and consent decides what may be recorded.
CREATE TABLE ctx_visitors (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  cookie_id       CHAR(36) NOT NULL,                 -- random UUID in a first-party cookie
  account_id      BIGINT UNSIGNED NULL,
  first_seen_at   DATETIME NOT NULL,
  last_seen_at    DATETIME NOT NULL,
  first_referrer  VARCHAR(500) NULL,
  utm_source      VARCHAR(100) NULL,
  utm_medium      VARCHAR(100) NULL,
  utm_campaign    VARCHAR(100) NULL,
  device_class    ENUM('desktop','tablet','mobile','unknown') NOT NULL DEFAULT 'unknown',
  country_code    CHAR(2) NULL,                      -- coarse location only
  consent_status  ENUM('unknown','granted','denied','withdrawn') NOT NULL DEFAULT 'unknown',
  consent_at      DATETIME NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_visitors_cookie (cookie_id),
  KEY ix_visitors_account (account_id),
  KEY ix_visitors_last_seen (last_seen_at),
  CONSTRAINT fk_visitors_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- One row per visit. Created at landing and sealed at exit. This replaces the idea of a session.
CREATE TABLE ctx_visits (
  id                   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  visitor_id           BIGINT UNSIGNED NOT NULL,
  started_at           DATETIME NOT NULL,
  ended_at             DATETIME NULL,
  sealed_at            DATETIME NULL,               -- set once; the profile is updated after sealing
  referral_source_id   SMALLINT UNSIGNED NULL,
  landing_url          VARCHAR(500) NOT NULL,
  exit_url             VARCHAR(500) NULL,
  device_class         ENUM('desktop','tablet','mobile','unknown') NOT NULL DEFAULT 'unknown',
  country_code         CHAR(2) NULL,
  ip_hash              CHAR(64) NULL,               -- salted hash, never the raw address
  converted            TINYINT(1) NOT NULL DEFAULT 0,
  duration_s           INT UNSIGNED NULL,
  is_bounce            TINYINT(1) NOT NULL DEFAULT 0,
  PRIMARY KEY (id),
  KEY ix_visits_visitor (visitor_id, started_at),
  KEY ix_visits_sealed (sealed_at),
  KEY ix_visits_source (referral_source_id),
  CONSTRAINT fk_visits_visitor FOREIGN KEY (visitor_id) REFERENCES ctx_visitors (id),
  CONSTRAINT fk_visits_source FOREIGN KEY (referral_source_id) REFERENCES dim_referral_source (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- The keys eng_events could not have when it was created (009_engagement.sql).
ALTER TABLE eng_events
  ADD CONSTRAINT fk_events_visit FOREIGN KEY (visit_id) REFERENCES ctx_visits (id),
  ADD CONSTRAINT fk_events_visitor FOREIGN KEY (visitor_id) REFERENCES ctx_visitors (id);

-- ---------- Intent: this visit only ----------

CREATE TABLE ctx_intent_state (
  visit_id               BIGINT UNSIGNED NOT NULL,
  overall_confidence     DECIMAL(3,2) NOT NULL DEFAULT 0.00,
  personalization_depth  ENUM('none','hints','partial','full') NOT NULL DEFAULT 'none',
                         -- worked out by the engine so the composer reads one field:
                         -- none 0 to 0.20, hints 0.20 to 0.40, partial 0.40 to 0.65, full 0.65 and up
  is_coherent            TINYINT(1) NOT NULL DEFAULT 1,   -- 0 when signals conflict. The composer stays cautious
  algorithm_version      VARCHAR(20) NULL,
  updated_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  sealed_at              DATETIME NULL,
  PRIMARY KEY (visit_id),
  CONSTRAINT fk_intent_state_visit FOREIGN KEY (visit_id) REFERENCES ctx_visits (id),
  CONSTRAINT ck_intent_confidence CHECK (overall_confidence BETWEEN 0 AND 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- One row per belief. A visit can hold several values for a dimension, each with a probability.
CREATE TABLE ctx_intent_dimension (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  visit_id      BIGINT UNSIGNED NOT NULL,
  dimension_id  SMALLINT UNSIGNED NOT NULL,
  value         VARCHAR(120) NOT NULL,               -- for example mohiniyattam, or programme_id:442
  probability   DECIMAL(4,3) NOT NULL,
  updated_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_intent_dimension_value (visit_id, dimension_id, value),
  KEY ix_intent_dimension_dimension (dimension_id),
  CONSTRAINT fk_intent_dim_state FOREIGN KEY (visit_id) REFERENCES ctx_intent_state (visit_id),
  CONSTRAINT fk_intent_dim_dimension FOREIGN KEY (dimension_id) REFERENCES dim_intent_dimension (id),
  CONSTRAINT ck_intent_probability CHECK (probability BETWEEN 0 AND 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Conversation ----------

-- Each turn between the visitor and the agent. Either side can start. There is no scripted prompt table:
-- the agent reasons from the visitor's intent and the content.
CREATE TABLE ctx_conversation_exchange (
  id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  visit_id          BIGINT UNSIGNED NOT NULL,
  turn_no           SMALLINT UNSIGNED NOT NULL,
  speaker           ENUM('visitor','agent') NOT NULL,
  message_text      TEXT NULL,
  input_method      VARCHAR(30) NULL,                -- for example multiple_choice, free_text
  options_presented JSON NULL,                       -- the choices shown, for multiple-choice turns
  response_ms       INT UNSIGNED NULL,               -- how long the visitor took to answer
  page_location     VARCHAR(160) NULL,               -- where on the page it happened, for example the block slug
  occurred_at       DATETIME(3) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_exchange_turn (visit_id, turn_no),
  CONSTRAINT fk_exchange_visit FOREIGN KEY (visit_id) REFERENCES ctx_visits (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- What the engine concluded from a turn, for example learning_state = beginner.
CREATE TABLE ctx_conversation_signal (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  exchange_id   BIGINT UNSIGNED NOT NULL,
  signal_key    VARCHAR(60) NOT NULL,
  signal_value  VARCHAR(255) NOT NULL,
  confidence    DECIMAL(3,2) NULL,
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_conv_signal_exchange (exchange_id),
  KEY ix_conv_signal_key (signal_key, signal_value),
  CONSTRAINT fk_conv_signal_exchange FOREIGN KEY (exchange_id) REFERENCES ctx_conversation_exchange (id),
  CONSTRAINT ck_conv_signal_confidence CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Profile: all visits, built up over time ----------

-- The long-term picture of a person. Updated in batches after each visit is sealed.
-- It can belong to a signed-in account, or to a returning visitor with no account. When the
-- visitor registers, the two merge: account_id is set on the same profile.
CREATE TABLE usr_learner_profile (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id         BIGINT UNSIGNED NULL,
  visitor_id         BIGINT UNSIGNED NULL,
  age_range          VARCHAR(20) NULL,
  country_id         SMALLINT UNSIGNED NULL,
  language_id        SMALLINT UNSIGNED NULL,
  for_self_or_child  ENUM('self','child','unknown') NOT NULL DEFAULT 'unknown',
  primary_device     ENUM('desktop','tablet','mobile','unknown') NOT NULL DEFAULT 'unknown',
  typical_visit_hour TINYINT UNSIGNED NULL,          -- 0 to 23, the hour of day they usually visit
  content_preference VARCHAR(40) NULL,               -- programme, video or article
  learning_state_id  SMALLINT UNSIGNED NULL,
  visit_count        INT UNSIGNED NOT NULL DEFAULT 0,
  purchase_count     INT UNSIGNED NOT NULL DEFAULT 0,
  last_visit_at      DATETIME NULL,
  last_purchase_at   DATETIME NULL,
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_learner_profile_account (account_id),
  UNIQUE KEY uq_learner_profile_visitor (visitor_id),
  CONSTRAINT fk_learner_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_learner_visitor FOREIGN KEY (visitor_id) REFERENCES ctx_visitors (id),
  CONSTRAINT fk_learner_country FOREIGN KEY (country_id) REFERENCES dim_countries (id),
  CONSTRAINT fk_learner_language FOREIGN KEY (language_id) REFERENCES dim_language (id),
  CONSTRAINT fk_learner_state FOREIGN KEY (learning_state_id) REFERENCES dim_learning_state (id),
  CONSTRAINT ck_learner_owner CHECK (account_id IS NOT NULL OR visitor_id IS NOT NULL),
  CONSTRAINT ck_learner_hour CHECK (typical_visit_hour IS NULL OR typical_visit_hour <= 23)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Interest scores per dimension. The composer reads effective_score, which is raw_score
-- times the decay factor, worked out in advance so no formula runs when a page is built.
CREATE TABLE usr_profile_interest (
  profile_id       BIGINT UNSIGNED NOT NULL,
  dimension_id     SMALLINT UNSIGNED NOT NULL,
  value            VARCHAR(120) NOT NULL,
  raw_score        DECIMAL(10,4) NOT NULL DEFAULT 0,
  decay_factor     DECIMAL(5,4) NOT NULL DEFAULT 1,
  effective_score  DECIMAL(10,4) NOT NULL DEFAULT 0,
  updated_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (profile_id, dimension_id, value),
  KEY ix_profile_interest_rank (profile_id, dimension_id, effective_score),
  CONSTRAINT fk_profile_interest_profile FOREIGN KEY (profile_id) REFERENCES usr_learner_profile (id),
  CONSTRAINT fk_profile_interest_dimension FOREIGN KEY (dimension_id) REFERENCES dim_intent_dimension (id),
  CONSTRAINT ck_profile_decay CHECK (decay_factor BETWEEN 0 AND 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- The journey steps a person has reached. Step slugs are defined in code, not in a table.
CREATE TABLE usr_profile_journey (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  profile_id     BIGINT UNSIGNED NOT NULL,
  experience_id  SMALLINT UNSIGNED NOT NULL,
  journey_step   VARCHAR(60) NOT NULL,               -- for example first-lesson
  visit_id       BIGINT UNSIGNED NULL,
  reached_at     DATETIME NOT NULL,
  PRIMARY KEY (id),
  KEY ix_profile_journey_profile (profile_id, experience_id, reached_at),
  CONSTRAINT fk_profile_journey_profile FOREIGN KEY (profile_id) REFERENCES usr_learner_profile (id),
  CONSTRAINT fk_profile_journey_experience FOREIGN KEY (experience_id) REFERENCES dim_experience (id),
  CONSTRAINT fk_profile_journey_visit FOREIGN KEY (visit_id) REFERENCES ctx_visits (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
