-- 008_revenue.sql: phase 4. How the money from a sale is split, and how contributors are paid.
-- Target: MySQL 8.0+ (CHECK constraints are enforced from 8.0.16), InnoDB, utf8mb4.
-- Sources: legacy tb_revenue_deduction_heads, tb_revenue_settings_new,
--          tb_revenue_settings_new_head_split, tb_revenue_generate, tb_revenue_generate_sub,
--          tb_class_music_payment.
--
-- How a legacy split works (read from 800 settings and 5,000 lines in the dump):
--   one setting = one programme + one price package + a date range.
--   Its six lines are: payment gateway charge, GST and marketing, taken off the top;
--   the guru's share and the admin's share, which split what is left; and TDS, taken from
--   the guru's share. The legacy head column after_total_deduction (n, y, g) looks like
--   these three stages. That reading is recorded as an open question.
--
-- Data note: tb_revenue_generate and tb_revenue_generate_sub are empty in the dump, so the
-- revenue entry and line tables are designed from those columns only.
-- Payments to artists for a project (tb_class_music_payment) are payouts that point at the
-- project's cnt_item, as ADR-001 decided. Content never writes these rows.

-- The kinds of deduction and share. A short, admin-managed list.
CREATE TABLE rev_deduction_head (
  id            SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code          VARCHAR(40) NOT NULL,                -- for example gateway_charge, gst, tds
  title         VARCHAR(120) NOT NULL,
  stage         ENUM('off_the_top','share','from_share') NOT NULL,
                -- off_the_top: taken from the sale first. share: a part of what is left.
                -- from_share: taken from a payee's share (TDS).
  is_payee_line TINYINT(1) NOT NULL DEFAULT 0,       -- 1 when the amount goes to a contributor
  sort_order    SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  is_active     TINYINT(1) NOT NULL DEFAULT 1,
  legacy_id     INT UNSIGNED NULL,
  legacy_stage  CHAR(1) NULL,                        -- legacy after_total_deduction as it was
  PRIMARY KEY (id),
  UNIQUE KEY uq_deduction_head_code (code),
  UNIQUE KEY uq_deduction_head_legacy (legacy_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- A split rule applies to one class (and, if set, one price) between two dates.
CREATE TABLE rev_split_rule (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  item_id      BIGINT UNSIGNED NOT NULL,             -- the class
  price_id     BIGINT UNSIGNED NULL,                 -- the cnt_price row it covers, NULL for any price
  valid_from   DATE NOT NULL,
  valid_to     DATE NULL,
  is_active    TINYINT(1) NOT NULL DEFAULT 1,
  legacy_id    BIGINT UNSIGNED NULL,
  created_by   BIGINT UNSIGNED NULL,
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_split_rule_legacy (legacy_id),
  KEY ix_split_rule_item (item_id, is_active, valid_from),
  KEY ix_split_rule_price (price_id),
  CONSTRAINT fk_splitrule_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_splitrule_price FOREIGN KEY (price_id) REFERENCES cnt_price (id),
  CONSTRAINT fk_splitrule_created_by FOREIGN KEY (created_by) REFERENCES usr_accounts (id),
  CONSTRAINT ck_splitrule_dates CHECK (valid_to IS NULL OR valid_to >= valid_from)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE rev_split_rule_line (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  rule_id         BIGINT UNSIGNED NOT NULL,
  head_id         SMALLINT UNSIGNED NOT NULL,
  contributor_id  BIGINT UNSIGNED NULL,              -- the payee, for lines that pay a contributor
  percent         DECIMAL(6,3) NOT NULL,             -- for example 4, 5.5, 18, 40
  is_active       TINYINT(1) NOT NULL DEFAULT 1,
  legacy_id       BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_split_line_legacy (legacy_id),
  KEY ix_split_line_rule (rule_id),
  KEY ix_split_line_contributor (contributor_id),
  CONSTRAINT fk_splitline_rule FOREIGN KEY (rule_id) REFERENCES rev_split_rule (id),
  CONSTRAINT fk_splitline_head FOREIGN KEY (head_id) REFERENCES rev_deduction_head (id),
  CONSTRAINT fk_splitline_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT ck_splitline_percent CHECK (percent >= 0 AND percent <= 100)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- The result of applying a rule to one sold item. One entry per order line.
CREATE TABLE rev_revenue_entry (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_item_id  BIGINT UNSIGNED NOT NULL,
  rule_id        BIGINT UNSIGNED NULL,               -- the rule used, kept for audit
  gross_amount   DECIMAL(12,2) NOT NULL,
  currency       CHAR(3) NOT NULL,
  status         ENUM('calculated','reversed') NOT NULL DEFAULT 'calculated',
  legacy_id      BIGINT UNSIGNED NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_revenue_entry_order_item (order_item_id),
  UNIQUE KEY uq_revenue_entry_legacy (legacy_id),
  KEY ix_revenue_entry_rule (rule_id),
  CONSTRAINT fk_revenue_orderitem FOREIGN KEY (order_item_id) REFERENCES txn_order_item (id),
  CONSTRAINT fk_revenue_rule FOREIGN KEY (rule_id) REFERENCES rev_split_rule (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- One row per head. Lines that pay a contributor are what a payout settles.
CREATE TABLE rev_revenue_line (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  entry_id        BIGINT UNSIGNED NOT NULL,
  head_id         SMALLINT UNSIGNED NOT NULL,
  contributor_id  BIGINT UNSIGNED NULL,
  amount          DECIMAL(12,2) NOT NULL,
  rule_line_id    BIGINT UNSIGNED NULL,
  legacy_id       BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_revenue_line_legacy (legacy_id),
  KEY ix_revenue_line_entry (entry_id),
  KEY ix_revenue_line_contributor (contributor_id),
  CONSTRAINT fk_revline_entry FOREIGN KEY (entry_id) REFERENCES rev_revenue_entry (id),
  CONSTRAINT fk_revline_head FOREIGN KEY (head_id) REFERENCES rev_deduction_head (id),
  CONSTRAINT fk_revline_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_revline_rule_line FOREIGN KEY (rule_line_id) REFERENCES rev_split_rule_line (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- A payment to a contributor. The person who asks for it cannot be the person who approves it:
-- the database refuses a payout whose approver is its requester.
CREATE TABLE rev_payout (
  id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contributor_id    BIGINT UNSIGNED NOT NULL,
  bank_account_id   BIGINT UNSIGNED NULL,
  kind              ENUM('sales_share','project_fee') NOT NULL DEFAULT 'sales_share',
  project_item_id   BIGINT UNSIGNED NULL,            -- for project_fee: the project (ADR-001)
  amount            DECIMAL(12,2) NOT NULL,
  currency          CHAR(3) NOT NULL DEFAULT 'INR',
  status            ENUM('requested','approved','paid','cancelled') NOT NULL DEFAULT 'requested',
  requested_by      BIGINT UNSIGNED NOT NULL,
  approved_by       BIGINT UNSIGNED NULL,
  approved_at       DATETIME NULL,
  paid_on           DATE NULL,
  payment_reference VARCHAR(100) NULL,
  remarks           VARCHAR(500) NULL,
  legacy_id         BIGINT UNSIGNED NULL,
  created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_payout_legacy (legacy_id),
  KEY ix_payout_contributor (contributor_id, status),
  KEY ix_payout_project (project_item_id),
  CONSTRAINT fk_payout_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_payout_bank FOREIGN KEY (bank_account_id) REFERENCES usr_bank_accounts (id),
  CONSTRAINT fk_payout_project FOREIGN KEY (project_item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_payout_requested_by FOREIGN KEY (requested_by) REFERENCES usr_accounts (id),
  CONSTRAINT fk_payout_approved_by FOREIGN KEY (approved_by) REFERENCES usr_accounts (id),
  CONSTRAINT ck_payout_separate_approver CHECK (approved_by IS NULL OR approved_by <> requested_by),
  CONSTRAINT ck_payout_amount CHECK (amount >= 0),
  CONSTRAINT ck_payout_paid_needs_approval CHECK (status NOT IN ('approved','paid') OR approved_by IS NOT NULL)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- What a payout settles. A revenue line can be paid once: the unique key stops a double payment.
CREATE TABLE rev_payout_line (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  payout_id        BIGINT UNSIGNED NOT NULL,
  revenue_line_id  BIGINT UNSIGNED NULL,             -- NULL for a project fee, which has no sale behind it
  amount           DECIMAL(12,2) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_payout_line_revenue (revenue_line_id),
  KEY ix_payout_line_payout (payout_id),
  CONSTRAINT fk_payline_payout FOREIGN KEY (payout_id) REFERENCES rev_payout (id),
  CONSTRAINT fk_payline_revline FOREIGN KEY (revenue_line_id) REFERENCES rev_revenue_line (id),
  CONSTRAINT ck_payline_amount CHECK (amount >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
