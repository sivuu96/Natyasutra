-- Visitors. Anonymous visitors and their visits, before and after they sign in.
-- Part of the baseline schema written by db/tools/make_baseline.py on 2026-12-11. A note marked (NNN_name.sql) is from that older file, in git under the tag
-- before-squash.

-- A browser, known by a first-party cookie. Linked to an account once the person signs in.
-- Visitor data is kept for 12 months (proposed), and consent decides what may be recorded.
-- Columns:
--   cookie_id: random UUID in a first-party cookie
--   country_code: coarse location only
CREATE TABLE ctx_visitors (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  cookie_id char(36) NOT NULL,
  account_id bigint unsigned DEFAULT NULL,
  first_seen_at datetime NOT NULL,
  last_seen_at datetime NOT NULL,
  first_referrer varchar(500) DEFAULT NULL,
  utm_source varchar(100) DEFAULT NULL,
  utm_medium varchar(100) DEFAULT NULL,
  utm_campaign varchar(100) DEFAULT NULL,
  device_class enum('desktop','tablet','mobile','unknown') NOT NULL DEFAULT 'unknown',
  country_code char(2) DEFAULT NULL,
  consent_status enum('unknown','granted','denied','withdrawn') NOT NULL DEFAULT 'unknown',
  consent_at datetime DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_visitors_cookie (cookie_id),
  KEY ix_visitors_account (account_id),
  KEY ix_visitors_last_seen (last_seen_at),
  CONSTRAINT fk_visitors_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- One row per visit. Created at landing and sealed at exit. This replaces the idea of a session.
-- Columns:
--   sealed_at: set once; the profile is updated after sealing
--   ip_hash: salted hash, never the raw address
CREATE TABLE ctx_visits (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  visitor_id bigint unsigned NOT NULL,
  started_at datetime NOT NULL,
  ended_at datetime DEFAULT NULL,
  sealed_at datetime DEFAULT NULL,
  referral_source_id smallint unsigned DEFAULT NULL,
  landing_url varchar(500) NOT NULL,
  exit_url varchar(500) DEFAULT NULL,
  device_class enum('desktop','tablet','mobile','unknown') NOT NULL DEFAULT 'unknown',
  country_code char(2) DEFAULT NULL,
  ip_hash char(64) DEFAULT NULL,
  converted tinyint(1) NOT NULL DEFAULT '0',
  duration_s int unsigned DEFAULT NULL,
  is_bounce tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (id),
  KEY ix_visits_visitor (visitor_id,started_at),
  KEY ix_visits_sealed (sealed_at),
  KEY ix_visits_source (referral_source_id),
  CONSTRAINT fk_visits_source FOREIGN KEY (referral_source_id) REFERENCES dim_referral_source (id),
  CONSTRAINT fk_visits_visitor FOREIGN KEY (visitor_id) REFERENCES ctx_visitors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Each turn between the visitor and the agent. Either side can start. There is no scripted prompt table:
-- the agent reasons from the visitor's intent and the content.
-- Columns:
--   input_method: for example multiple_choice, free_text
--   options_presented: the choices shown, for multiple-choice turns
--   response_ms: how long the visitor took to answer
--   page_location: where on the page it happened, for example the block slug
CREATE TABLE ctx_conversation_exchange (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  visit_id bigint unsigned NOT NULL,
  turn_no smallint unsigned NOT NULL,
  speaker enum('visitor','agent') NOT NULL,
  message_text text,
  input_method varchar(30) DEFAULT NULL,
  options_presented json DEFAULT NULL,
  response_ms int unsigned DEFAULT NULL,
  page_location varchar(160) DEFAULT NULL,
  occurred_at datetime(3) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_exchange_turn (visit_id,turn_no),
  CONSTRAINT fk_exchange_visit FOREIGN KEY (visit_id) REFERENCES ctx_visits (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- What the engine concluded from a turn, for example learning_state = beginner.
CREATE TABLE ctx_conversation_signal (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  exchange_id bigint unsigned NOT NULL,
  signal_key varchar(60) NOT NULL,
  signal_value varchar(255) NOT NULL,
  confidence decimal(3,2) DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_conv_signal_exchange (exchange_id),
  KEY ix_conv_signal_key (signal_key,signal_value),
  CONSTRAINT fk_conv_signal_exchange FOREIGN KEY (exchange_id) REFERENCES ctx_conversation_exchange (id),
  CONSTRAINT ck_conv_signal_confidence CHECK (((confidence is null) or (confidence between 0 and 1)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   personalization_depth: worked out by the engine so the composer reads one field: none 0 to 0.20, hints 0.20 to 0.40, partial 0.40 to 0.65, full 0.65 and up
--   is_coherent: 0 when signals conflict. The composer stays cautious
CREATE TABLE ctx_intent_state (
  visit_id bigint unsigned NOT NULL,
  overall_confidence decimal(3,2) NOT NULL DEFAULT '0.00',
  personalization_depth enum('none','hints','partial','full') NOT NULL DEFAULT 'none',
  is_coherent tinyint(1) NOT NULL DEFAULT '1',
  algorithm_version varchar(20) DEFAULT NULL,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  sealed_at datetime DEFAULT NULL,
  PRIMARY KEY (visit_id),
  CONSTRAINT fk_intent_state_visit FOREIGN KEY (visit_id) REFERENCES ctx_visits (id),
  CONSTRAINT ck_intent_confidence CHECK ((overall_confidence between 0 and 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- One row per belief. A visit can hold several values for a dimension, each with a probability.
-- Columns:
--   value: for example mohiniyattam, or programme_id:442
CREATE TABLE ctx_intent_dimension (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  visit_id bigint unsigned NOT NULL,
  dimension_id smallint unsigned NOT NULL,
  value varchar(120) NOT NULL,
  probability decimal(4,3) NOT NULL,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_intent_dimension_value (visit_id,dimension_id,value),
  KEY ix_intent_dimension_dimension (dimension_id),
  CONSTRAINT fk_intent_dim_dimension FOREIGN KEY (dimension_id) REFERENCES dim_intent_dimension (id),
  CONSTRAINT fk_intent_dim_state FOREIGN KEY (visit_id) REFERENCES ctx_intent_state (visit_id),
  CONSTRAINT ck_intent_probability CHECK ((probability between 0 and 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
