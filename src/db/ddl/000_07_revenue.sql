-- Revenue. How sales are split and paid: deduction heads, rates, class exceptions, revenue entries and payouts.
-- Part of the baseline schema written by db/tools/make_baseline.py on 2026-12-11. A note marked (NNN_name.sql) is from that older file, in git under the tag
-- before-squash.

-- The kinds of deduction and share. A short, admin-managed list.
-- Columns:
--   code: for example gateway_charge, gst, tds
--   stage: off_the_top: taken from the sale first. share: a part of what is left. from_share: taken from a payee's share (TDS).
--   is_payee_line: 1 when the amount goes to a contributor
--   legacy_stage: legacy after_total_deduction as it was
CREATE TABLE rev_deduction_head (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(40) NOT NULL,
  title varchar(120) NOT NULL,
  stage enum('off_the_top','share','from_share') NOT NULL,
  is_payee_line tinyint(1) NOT NULL DEFAULT '0',
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_id int unsigned DEFAULT NULL,
  legacy_stage char(1) DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_deduction_head_code (code),
  UNIQUE KEY uq_deduction_head_legacy (legacy_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- A payment to a contributor. The person who asks for it cannot be the person who approves it:
-- the database refuses a payout whose approver is its requester.
-- Columns:
--   project_item_id: for project_fee: the project (ADR-001)
CREATE TABLE rev_payout (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  contributor_id bigint unsigned NOT NULL,
  bank_account_id bigint unsigned DEFAULT NULL,
  kind enum('sales_share','project_fee','workshop_fee') NOT NULL DEFAULT 'sales_share',
  project_item_id bigint unsigned DEFAULT NULL,
  period_from date DEFAULT NULL,
  period_to date DEFAULT NULL,
  amount decimal(12,2) NOT NULL,
  currency char(3) NOT NULL DEFAULT 'INR',
  status enum('requested','approved','paid','cancelled') NOT NULL DEFAULT 'requested',
  requested_by bigint unsigned NOT NULL,
  approved_by bigint unsigned DEFAULT NULL,
  approved_at datetime DEFAULT NULL,
  paid_on date DEFAULT NULL,
  payment_reference varchar(100) DEFAULT NULL,
  remarks varchar(500) DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_payout_legacy (legacy_id),
  KEY ix_payout_contributor (contributor_id,status),
  KEY ix_payout_project (project_item_id),
  KEY fk_payout_bank (bank_account_id),
  KEY fk_payout_requested_by (requested_by),
  KEY fk_payout_approved_by (approved_by),
  CONSTRAINT fk_payout_approved_by FOREIGN KEY (approved_by) REFERENCES usr_accounts (id),
  CONSTRAINT fk_payout_bank FOREIGN KEY (bank_account_id) REFERENCES usr_bank_accounts (id),
  CONSTRAINT fk_payout_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_payout_project FOREIGN KEY (project_item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_payout_requested_by FOREIGN KEY (requested_by) REFERENCES usr_accounts (id),
  CONSTRAINT ck_payout_amount CHECK ((amount >= 0)),
  CONSTRAINT ck_payout_paid_needs_approval CHECK (((status not in ('approved','paid')) or (approved_by is not null))),
  CONSTRAINT ck_payout_separate_approver CHECK (((approved_by is null) or (approved_by <> requested_by)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- rev_rate  One percentage for a head, from a date until the next row for the same head (and person).
--           contributor_id NULL: a site rate. contributor_id set: that person's own share; a row there
--           with percent NULL means "back to the site's standard share" from that date.
CREATE TABLE rev_rate (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  head_id smallint unsigned NOT NULL,
  contributor_id bigint unsigned DEFAULT NULL,
  percent decimal(6,3) DEFAULT NULL,
  valid_from date NOT NULL,
  note varchar(255) DEFAULT NULL,
  created_by bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_rate_head (head_id,contributor_id,valid_from),
  KEY ix_rate_contributor (contributor_id),
  KEY fk_rate_created_by (created_by),
  CONSTRAINT fk_rate_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_rate_created_by FOREIGN KEY (created_by) REFERENCES usr_accounts (id),
  CONSTRAINT fk_rate_head FOREIGN KEY (head_id) REFERENCES rev_deduction_head (id),
  CONSTRAINT ck_rate_percent CHECK (((percent is null) or ((percent >= 0) and (percent <= 100)))),
  CONSTRAINT ck_rate_site_has_percent CHECK (((percent is not null) or (contributor_id is not null)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- A split rule applies to one class (and, if set, one price) between two dates.
-- (046_revenue_rates.sql) rev_split_rule.kind  'full': a rule with every line, as the old site kept them (history; it still splits
--                      sales in its dates). 'exception': a class's own marketing or shares; the rest
--                      comes from the rates.
-- Columns:
--   item_id: the class
--   price_id: the cnt_price row it covers, NULL for any price
CREATE TABLE rev_split_rule (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  item_id bigint unsigned NOT NULL,
  price_id bigint unsigned DEFAULT NULL,
  kind enum('full','exception') NOT NULL DEFAULT 'full',
  valid_from date NOT NULL,
  valid_to date DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_id bigint unsigned DEFAULT NULL,
  created_by bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_split_rule_legacy (legacy_id),
  KEY ix_split_rule_item (item_id,is_active,valid_from),
  KEY ix_split_rule_price (price_id),
  KEY fk_splitrule_created_by (created_by),
  CONSTRAINT fk_splitrule_created_by FOREIGN KEY (created_by) REFERENCES usr_accounts (id),
  CONSTRAINT fk_splitrule_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_splitrule_price FOREIGN KEY (price_id) REFERENCES cnt_price (id),
  CONSTRAINT ck_splitrule_dates CHECK (((valid_to is null) or (valid_to >= valid_from)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- The result of applying a rule to one sold item. One entry per order line.
-- Columns:
--   rule_id: the rule used, kept for audit
CREATE TABLE rev_revenue_entry (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  order_item_id bigint unsigned NOT NULL,
  rule_id bigint unsigned DEFAULT NULL,
  gross_amount decimal(12,2) NOT NULL,
  currency char(3) NOT NULL,
  status enum('calculated','reversed') NOT NULL DEFAULT 'calculated',
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_revenue_entry_order_item (order_item_id),
  UNIQUE KEY uq_revenue_entry_legacy (legacy_id),
  KEY ix_revenue_entry_rule (rule_id),
  CONSTRAINT fk_revenue_orderitem FOREIGN KEY (order_item_id) REFERENCES txn_order_item (id),
  CONSTRAINT fk_revenue_rule FOREIGN KEY (rule_id) REFERENCES rev_split_rule (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   contributor_id: the payee, for lines that pay a contributor
--   percent: for example 4, 5.5, 18, 40
CREATE TABLE rev_split_rule_line (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  rule_id bigint unsigned NOT NULL,
  head_id smallint unsigned NOT NULL,
  contributor_id bigint unsigned DEFAULT NULL,
  percent decimal(6,3) NOT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_split_line_legacy (legacy_id),
  KEY ix_split_line_rule (rule_id),
  KEY ix_split_line_contributor (contributor_id),
  KEY fk_splitline_head (head_id),
  CONSTRAINT fk_splitline_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_splitline_head FOREIGN KEY (head_id) REFERENCES rev_deduction_head (id),
  CONSTRAINT fk_splitline_rule FOREIGN KEY (rule_id) REFERENCES rev_split_rule (id),
  CONSTRAINT ck_splitline_percent CHECK (((percent >= 0) and (percent <= 100)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- One row per head. Lines that pay a contributor are what a payout settles.
CREATE TABLE rev_revenue_line (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  entry_id bigint unsigned NOT NULL,
  item_id bigint unsigned DEFAULT NULL,
  item_percent decimal(6,3) DEFAULT NULL,
  head_id smallint unsigned NOT NULL,
  contributor_id bigint unsigned DEFAULT NULL,
  amount decimal(12,2) NOT NULL,
  percent decimal(6,3) DEFAULT NULL,
  rule_line_id bigint unsigned DEFAULT NULL,
  rate_id bigint unsigned DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_revenue_line_legacy (legacy_id),
  KEY ix_revenue_line_entry (entry_id),
  KEY ix_revenue_line_contributor (contributor_id),
  KEY fk_revline_head (head_id),
  KEY fk_revline_rule_line (rule_line_id),
  KEY ix_revenue_line_rate (rate_id),
  KEY ix_revline_item (item_id),
  CONSTRAINT fk_revline_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_revline_entry FOREIGN KEY (entry_id) REFERENCES rev_revenue_entry (id),
  CONSTRAINT fk_revline_head FOREIGN KEY (head_id) REFERENCES rev_deduction_head (id),
  CONSTRAINT fk_revline_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_revline_rate FOREIGN KEY (rate_id) REFERENCES rev_rate (id),
  CONSTRAINT fk_revline_rule_line FOREIGN KEY (rule_line_id) REFERENCES rev_split_rule_line (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- What a payout settles. A revenue line can be paid once: the unique key stops a double payment.
-- Columns:
--   revenue_line_id: NULL for a project fee, which has no sale behind it
CREATE TABLE rev_payout_line (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  payout_id bigint unsigned NOT NULL,
  revenue_line_id bigint unsigned DEFAULT NULL,
  amount decimal(12,2) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_payout_line_revenue (revenue_line_id),
  KEY ix_payout_line_payout (payout_id),
  CONSTRAINT fk_payline_payout FOREIGN KEY (payout_id) REFERENCES rev_payout (id),
  CONSTRAINT fk_payline_revline FOREIGN KEY (revenue_line_id) REFERENCES rev_revenue_line (id),
  CONSTRAINT ck_payline_amount CHECK ((amount >= 0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
