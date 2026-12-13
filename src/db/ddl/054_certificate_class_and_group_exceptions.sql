-- Review of 2026-12-13.
--
-- 1. A certificate is for a class. The class it was for is kept with each download (NULL for the old site's
--    downloads where it can't be told). The order column goes: the old site's purchase number matched none of
--    the customer's orders, so it was empty on every row, and the class and the customer say what it is for.
ALTER TABLE eng_certificate_download
  DROP FOREIGN KEY fk_certificate_order,
  DROP INDEX ix_certificate_order,
  DROP COLUMN order_id,
  ADD COLUMN item_id bigint unsigned NULL AFTER account_id,
  ADD KEY ix_certificate_item (item_id),
  ADD CONSTRAINT fk_certificate_item FOREIGN KEY (item_id) REFERENCES cnt_item (id);

-- 2. A class exception can cover several classes at once: for example a guru's classes launched before a date,
--    ticked by hand. Such a group exception has a name and no item_id of its own; its classes are listed in
--    rev_split_rule_item. A class's own exception still comes before a group's.
ALTER TABLE rev_split_rule
  MODIFY item_id bigint unsigned NULL,
  ADD COLUMN name varchar(160) NULL AFTER item_id;

CREATE TABLE rev_split_rule_item (
  rule_id bigint unsigned NOT NULL,
  item_id bigint unsigned NOT NULL,
  PRIMARY KEY (rule_id, item_id),
  KEY ix_split_rule_item_item (item_id),
  CONSTRAINT fk_split_rule_item_rule FOREIGN KEY (rule_id) REFERENCES rev_split_rule (id),
  CONSTRAINT fk_split_rule_item_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
