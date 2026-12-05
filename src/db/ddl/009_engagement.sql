-- 009_engagement.sql: phase 5. What visitors and customers do: events, ratings, feedback, certificates.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
-- Sources: legacy tb_rating_review, tb_feedback, tb_feedback_class, tb_certificate_download,
--          and tb_music_list (the 2,586 rows with no user, kept as activity, ADR-005).
-- Not created: discussions and evaluations (on hold), and the legacy tb_feedback_interests and
-- tb_feedback_topics, which have no rows in the dump.
--
-- Privacy: raw IP addresses from the legacy tables are not carried over. Where a visitor or
-- visit is known, eng_events links to it, and the visitor tables hold only coarse location.
--
-- eng_events points at ctx_visitors, ctx_visits (phase 7) and cms_block, cms_block_slot (phase 6).
-- Those tables don't exist yet, so the columns are plain ids now. The foreign keys are added
-- by the later files, once the tables exist.

-- Everything that happens, in order: page views, class views, clicks, searches, cart changes.
-- Purchases are not events. They come from orders (txn_order_item).
CREATE TABLE eng_events (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  visit_id           BIGINT UNSIGNED NULL,           -- FK to ctx_visits, added in phase 7
  visitor_id         BIGINT UNSIGNED NULL,           -- FK to ctx_visitors, added in phase 7
  account_id         BIGINT UNSIGNED NULL,
  event_type         VARCHAR(40) NOT NULL,           -- page_view, class_viewed, click, search, add_to_cart ...
  subject_type       VARCHAR(40) NULL,               -- 'cnt_item' for content
  subject_id         BIGINT UNSIGNED NULL,
  placement_block_id BIGINT UNSIGNED NULL,           -- FK to cms_block, added in phase 6
  placement_slot_id  BIGINT UNSIGNED NULL,           -- FK to cms_block_slot, added in phase 6
  session_ref        VARCHAR(64) NULL,               -- a legacy session id, for imported rows only
  occurred_at        DATETIME(3) NOT NULL,
  payload            JSON NULL,
  legacy_table       VARCHAR(40) NULL,
  legacy_id          BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_events_legacy (legacy_table, legacy_id),
  KEY ix_events_visit (visit_id, occurred_at),
  KEY ix_events_visitor (visitor_id, occurred_at),
  KEY ix_events_account (account_id, occurred_at),
  KEY ix_events_subject (subject_type, subject_id, occurred_at),
  KEY ix_events_type (event_type, occurred_at),
  CONSTRAINT fk_events_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- A star rating with an optional written review, about any rated item (a class or a product).
-- Legacy item_type is not kept: the item says what it is (1 was a programme, 5 a product).
-- A person can rate an item more than once in the legacy data, so there is no unique key.
CREATE TABLE eng_rating_review (
  id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  item_id           BIGINT UNSIGNED NOT NULL,
  account_id        BIGINT UNSIGNED NOT NULL,
  rating            TINYINT UNSIGNED NOT NULL,
  review_text       TEXT NULL,
  moderation_status ENUM('pending','approved','rejected') NOT NULL DEFAULT 'pending',
                    -- legacy admin_approval: p = pending, a = approved to publish, r = rejected
  moderated_by      BIGINT UNSIGNED NULL,
  moderated_at      DATETIME NULL,
  legacy_id         BIGINT UNSIGNED NULL,
  created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  deleted_at        DATETIME NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_rating_legacy (legacy_id),
  KEY ix_rating_item (item_id, moderation_status, deleted_at),
  KEY ix_rating_account (account_id),
  CONSTRAINT fk_rating_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_rating_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_rating_moderated_by FOREIGN KEY (moderated_by) REFERENCES usr_accounts (id),
  CONSTRAINT ck_rating_range CHECK (rating BETWEEN 1 AND 5)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- The general feedback form. It can come from someone with no account.
-- The legacy age, gender and user-type fields are codes whose meaning is not confirmed,
-- so they are kept as the codes they were (see the open questions).
CREATE TABLE eng_feedback (
  id                      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id              BIGINT UNSIGNED NULL,
  name                    VARCHAR(255) NULL,
  email                   VARCHAR(255) NULL,
  phone_country_code      VARCHAR(8) NULL,
  phone                   VARCHAR(20) NULL,
  country_id              SMALLINT UNSIGNED NULL,
  state_id                SMALLINT UNSIGNED NULL,
  address_line            VARCHAR(500) NULL,
  comments                TEXT NULL,
  suggestion              TEXT NULL,
  video_url               VARCHAR(500) NULL,
  image_key               VARCHAR(500) NULL,
  wants_mailing_list      TINYINT(1) NOT NULL DEFAULT 0,
  legacy_age_code         TINYINT UNSIGNED NULL,
  legacy_gender_code      TINYINT UNSIGNED NULL,
  legacy_user_type_code   TINYINT UNSIGNED NULL,
  status                  ENUM('new','replied','closed','deleted') NOT NULL DEFAULT 'new',
  reply_text              TEXT NULL,
  replied_by              BIGINT UNSIGNED NULL,
  replied_at              DATETIME NULL,
  legacy_id               BIGINT UNSIGNED NULL,
  created_at              DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_feedback_legacy (legacy_id),
  KEY ix_feedback_status (status, created_at),
  CONSTRAINT fk_feedback_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_feedback_country FOREIGN KEY (country_id) REFERENCES dim_countries (id),
  CONSTRAINT fk_feedback_state FOREIGN KEY (state_id) REFERENCES dim_states (id),
  CONSTRAINT fk_feedback_replied_by FOREIGN KEY (replied_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- The classes a piece of feedback is about (legacy tb_feedback_class).
CREATE TABLE eng_feedback_item (
  feedback_id  BIGINT UNSIGNED NOT NULL,
  item_id      BIGINT UNSIGNED NOT NULL,
  legacy_id    BIGINT UNSIGNED NULL,
  PRIMARY KEY (feedback_id, item_id),
  UNIQUE KEY uq_feedback_item_legacy (legacy_id),
  KEY ix_feedback_item_item (item_id),
  CONSTRAINT fk_feedbackitem_feedback FOREIGN KEY (feedback_id) REFERENCES eng_feedback (id),
  CONSTRAINT fk_feedbackitem_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Each time a customer downloads a certificate. The name is kept as it was printed.
CREATE TABLE eng_certificate_download (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id       BIGINT UNSIGNED NOT NULL,
  order_id         BIGINT UNSIGNED NULL,             -- the order the certificate is for
  name_on_certificate VARCHAR(255) NOT NULL,
  downloaded_at    DATETIME NOT NULL,
  legacy_id        BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_certificate_legacy (legacy_id),
  KEY ix_certificate_account (account_id, downloaded_at),
  KEY ix_certificate_order (order_id),
  CONSTRAINT fk_certificate_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_certificate_order FOREIGN KEY (order_id) REFERENCES txn_order (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
