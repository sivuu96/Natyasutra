-- 026_legacy_business.sql: the old site's business history (2026-12-08).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- The full export of the old site (8 December 2026) has the customers, orders, payments, revenue and
-- payouts the first dump lacked. db/migrate_legacy_sales.py loads them. Decided by the business:
--
-- txn_order        A checkout that was never paid is an abandoned checkout, as on most shops: kept
--                  for history, closed, and off the main Orders list ('abandoned'). The old site's
--                  gateway leftovers (status 2) and its status 5 load as abandoned; failures as
--                  'failed'. New unpaid checkouts close after a time limit (cfg_setting).
-- usr_contributors shares_from: the day from which a person's share of sales counts as earned. The
--                  old site's tb_guru_basics.revenue_from (Guru Dr Pali Chandra: 1 April 2022).
--                  Shares before it are kept as history, and are not owed.
-- rev_payout       Gurus are paid once a year, for a financial year (April to March): period_from
--                  and period_to say which sales a payment covers. The old site's payouts (2020 to
--                  2023) have no period. 'workshop_fee' is a fee for a workshop, paid apart from the
--                  share of online sales (the old site's payouts marked Workshop), like a project fee.
-- cfg_setting      Settings that are one value for the whole site. The first: how many hours an
--                  unpaid checkout stays open before it counts as abandoned.

ALTER TABLE txn_order
  MODIFY status ENUM('initiated','at_gateway','paid','failed','refunded','cancelled','abandoned')
    NOT NULL DEFAULT 'initiated';

ALTER TABLE usr_contributors
  ADD COLUMN shares_from DATE NULL AFTER merged_into_id;

ALTER TABLE rev_payout
  MODIFY kind ENUM('sales_share','project_fee','workshop_fee') NOT NULL DEFAULT 'sales_share',
  ADD COLUMN period_from DATE NULL AFTER project_item_id,
  ADD COLUMN period_to DATE NULL AFTER period_from;

CREATE TABLE cfg_setting (
  code        VARCHAR(60) NOT NULL,
  int_value   INT NULL,
  updated_by  BIGINT UNSIGNED NULL,
  updated_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (code),
  CONSTRAINT fk_setting_updated_by FOREIGN KEY (updated_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO cfg_setting (code, int_value) VALUES ('checkout_close_hours', 24);
