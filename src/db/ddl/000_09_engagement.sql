-- Engagement. Events, reviews, feedback and certificate downloads.
-- Part of the baseline schema written by db/tools/make_baseline.py on 2026-12-11. A note marked (NNN_name.sql) is from that older file, in git under the tag
-- before-squash.

-- Each time a customer downloads a certificate. The name is kept as it was printed.
-- Columns:
--   order_id: the order the certificate is for
CREATE TABLE eng_certificate_download (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  account_id bigint unsigned NOT NULL,
  order_id bigint unsigned DEFAULT NULL,
  name_on_certificate varchar(255) NOT NULL,
  downloaded_at datetime NOT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_certificate_legacy (legacy_id),
  KEY ix_certificate_account (account_id,downloaded_at),
  KEY ix_certificate_order (order_id),
  CONSTRAINT fk_certificate_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_certificate_order FOREIGN KEY (order_id) REFERENCES txn_order (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Everything that happens, in order: page views, class views, clicks, searches, cart changes.
-- Purchases are not events. They come from orders (txn_order_item).
-- (010_composer.sql) Which block and slot produced a click. The columns in eng_events were created without the keys,
-- because these tables did not exist yet (009_engagement.sql).
-- (013_context_intent.sql) The keys eng_events could not have when it was created (009_engagement.sql).
-- Columns:
--   visit_id: FK to ctx_visits, added in phase 7
--   visitor_id: FK to ctx_visitors, added in phase 7
--   event_type: page_view, class_viewed, click, search, add_to_cart ...
--   subject_type: 'cnt_item' for content
--   placement_block_id: FK to cms_block, added in phase 6
--   placement_slot_id: FK to cms_block_slot, added in phase 6
--   session_ref: a legacy session id, for imported rows only
CREATE TABLE eng_events (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  visit_id bigint unsigned DEFAULT NULL,
  visitor_id bigint unsigned DEFAULT NULL,
  account_id bigint unsigned DEFAULT NULL,
  event_type varchar(40) NOT NULL,
  subject_type varchar(40) DEFAULT NULL,
  subject_id bigint unsigned DEFAULT NULL,
  placement_block_id bigint unsigned DEFAULT NULL,
  placement_slot_id bigint unsigned DEFAULT NULL,
  session_ref varchar(64) DEFAULT NULL,
  occurred_at datetime(3) NOT NULL,
  payload json DEFAULT NULL,
  legacy_table varchar(40) DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_events_legacy (legacy_table,legacy_id),
  KEY ix_events_visit (visit_id,occurred_at),
  KEY ix_events_visitor (visitor_id,occurred_at),
  KEY ix_events_account (account_id,occurred_at),
  KEY ix_events_subject (subject_type,subject_id,occurred_at),
  KEY ix_events_type (event_type,occurred_at),
  KEY fk_events_block (placement_block_id),
  KEY fk_events_slot (placement_slot_id),
  CONSTRAINT fk_events_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_events_block FOREIGN KEY (placement_block_id) REFERENCES cms_block (id),
  CONSTRAINT fk_events_slot FOREIGN KEY (placement_slot_id) REFERENCES cms_block_slot (id),
  CONSTRAINT fk_events_visit FOREIGN KEY (visit_id) REFERENCES ctx_visits (id),
  CONSTRAINT fk_events_visitor FOREIGN KEY (visitor_id) REFERENCES ctx_visitors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- The general feedback form. It can come from someone with no account.
-- The legacy age, gender and user-type fields are codes whose meaning is not confirmed,
-- so they are kept as the codes they were (see the open questions).
CREATE TABLE eng_feedback (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  account_id bigint unsigned DEFAULT NULL,
  name varchar(255) DEFAULT NULL,
  email varchar(255) DEFAULT NULL,
  phone_country_code varchar(8) DEFAULT NULL,
  phone varchar(20) DEFAULT NULL,
  country_id smallint unsigned DEFAULT NULL,
  state_id smallint unsigned DEFAULT NULL,
  address_line varchar(500) DEFAULT NULL,
  comments text,
  suggestion text,
  video_url varchar(500) DEFAULT NULL,
  image_key varchar(500) DEFAULT NULL,
  wants_mailing_list tinyint(1) NOT NULL DEFAULT '0',
  legacy_age_code tinyint unsigned DEFAULT NULL,
  legacy_gender_code tinyint unsigned DEFAULT NULL,
  legacy_user_type_code tinyint unsigned DEFAULT NULL,
  status enum('new','replied','closed','deleted') NOT NULL DEFAULT 'new',
  reply_text text,
  replied_by bigint unsigned DEFAULT NULL,
  replied_at datetime DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_feedback_legacy (legacy_id),
  KEY ix_feedback_status (status,created_at),
  KEY fk_feedback_account (account_id),
  KEY fk_feedback_country (country_id),
  KEY fk_feedback_state (state_id),
  KEY fk_feedback_replied_by (replied_by),
  CONSTRAINT fk_feedback_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_feedback_country FOREIGN KEY (country_id) REFERENCES dim_countries (id),
  CONSTRAINT fk_feedback_replied_by FOREIGN KEY (replied_by) REFERENCES usr_accounts (id),
  CONSTRAINT fk_feedback_state FOREIGN KEY (state_id) REFERENCES dim_states (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- The classes a piece of feedback is about (legacy tb_feedback_class).
CREATE TABLE eng_feedback_item (
  feedback_id bigint unsigned NOT NULL,
  item_id bigint unsigned NOT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (feedback_id,item_id),
  UNIQUE KEY uq_feedback_item_legacy (legacy_id),
  KEY ix_feedback_item_item (item_id),
  CONSTRAINT fk_feedbackitem_feedback FOREIGN KEY (feedback_id) REFERENCES eng_feedback (id),
  CONSTRAINT fk_feedbackitem_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- A star rating with an optional written review, about any rated item (a class or a product).
-- Legacy item_type is not kept: the item says what it is (1 was a programme, 5 a product).
-- A person can rate an item more than once in the legacy data, so there is no unique key.
-- Columns:
--   moderation_status: legacy admin_approval: p = pending, a = approved to publish, r = rejected
CREATE TABLE eng_rating_review (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  item_id bigint unsigned NOT NULL,
  account_id bigint unsigned NOT NULL,
  rating tinyint unsigned NOT NULL,
  review_text text,
  moderation_status enum('pending','approved','rejected') NOT NULL DEFAULT 'pending',
  moderated_by bigint unsigned DEFAULT NULL,
  moderated_at datetime DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  deleted_at datetime DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_rating_legacy (legacy_id),
  KEY ix_rating_item (item_id,moderation_status,deleted_at),
  KEY ix_rating_account (account_id),
  KEY fk_rating_moderated_by (moderated_by),
  KEY ix_rating_status (moderation_status,created_at),
  CONSTRAINT fk_rating_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_rating_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_rating_moderated_by FOREIGN KEY (moderated_by) REFERENCES usr_accounts (id),
  CONSTRAINT ck_rating_range CHECK ((rating between 1 and 5))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
