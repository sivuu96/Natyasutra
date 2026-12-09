-- 032_drop_coupons.sql: the coupon tables of 007_commerce.sql are replaced by the discount tables of
-- 031_discounts.sql. Target: MySQL 8.0+.
--
-- First, any coupon still in the old tables is copied into the discount tables, with its code, the items it
-- covers, the customers it was given to and the orders that used it. A fresh database has no coupons, so the
-- copy finds nothing; a database loaded before 031 (dev) keeps its coupons this way. The mapping is the one
-- migrate_legacy_rest.py uses for the old site's coupons. Then the old tables, and txn_order.coupon_id, go.
--
-- A coupon whose values break a discount rule is not copied: a percent coupon with no percentage, or an amount
-- coupon with no rupee amount. The old site's dump still has every coupon.

-- Each new discount remembers which coupon it came from while the copy runs.
ALTER TABLE txn_discount ADD COLUMN from_coupon_id BIGINT UNSIGNED NULL;

INSERT INTO txn_discount (name, public_label, description, kind, status, effect_type, value_percent, value_inr,
                          value_usd, valid_from, valid_to, max_uses_total, max_uses_per_account, max_discount_inr,
                          max_discount_usd, created_at, legacy_coupon_id, from_coupon_id)
SELECT LEFT(COALESCE(NULLIF(c.title, ''), c.code), 160), LEFT(NULLIF(c.title, ''), 160), c.description, 'coupon',
       CASE c.status WHEN 'active' THEN 'active' WHEN 'inactive' THEN 'paused' WHEN 'deleted' THEN 'archived'
                     ELSE 'draft' END,
       IF(c.discount_type = 'percent', 'percent_off', 'amount_off'),
       IF(c.discount_type = 'percent', c.discount_percent, NULL),
       IF(c.discount_type = 'percent', NULL, c.discount_amount_inr),
       IF(c.discount_type = 'percent', NULL, c.discount_amount_usd),
       COALESCE(c.valid_from, c.created_at),
       CASE WHEN c.valid_to IS NULL OR c.valid_to > COALESCE(c.valid_from, c.created_at) THEN c.valid_to
            ELSE COALESCE(c.valid_from, c.created_at) + INTERVAL 1 SECOND END,
       c.max_uses_total,
       IF(c.max_uses_total IS NOT NULL AND c.max_uses_per_account > c.max_uses_total, c.max_uses_total,
          c.max_uses_per_account),
       IF(c.discount_type = 'percent', c.discount_cap_inr, NULL),
       IF(c.discount_type = 'percent' AND c.discount_cap_inr IS NOT NULL, c.discount_cap_usd, NULL),
       c.created_at, c.legacy_id, c.id
FROM txn_coupon c
WHERE ((c.discount_type = 'percent' AND c.discount_percent > 0 AND c.discount_percent <= 100)
       OR (c.discount_type = 'amount' AND c.discount_amount_inr IS NOT NULL))
  AND NOT EXISTS (SELECT 1 FROM txn_discount_code dc WHERE dc.code = UPPER(c.code))
  AND (c.legacy_id IS NULL OR NOT EXISTS (SELECT 1 FROM txn_discount d WHERE d.legacy_coupon_id = c.legacy_id));

INSERT INTO txn_discount_code (discount_id, code, max_uses, legacy_coupon_id)
SELECT d.id, UPPER(c.code), c.max_uses_total, c.legacy_id
FROM txn_coupon c JOIN txn_discount d ON d.from_coupon_id = c.id;

INSERT IGNORE INTO txn_discount_item (discount_id, item_id, mode)
SELECT d.id, ci.item_id, 'include'
FROM txn_coupon_item ci JOIN txn_discount d ON d.from_coupon_id = ci.coupon_id;

INSERT IGNORE INTO txn_discount_account (discount_id, account_id)
SELECT d.id, ca.account_id
FROM txn_coupon_account ca JOIN txn_discount d ON d.from_coupon_id = ca.coupon_id;

-- A paid order used the coupon once; a refunded order's use is reversed. Other orders only record the coupon.
INSERT INTO txn_discount_redemption (discount_id, code_id, order_id, account_id, amount_inr, amount_usd, status,
                                     created_at)
SELECT d.id, dc.id, o.id, o.account_id, o.discount_inr, o.discount_usd,
       IF(o.status = 'refunded', 'reversed', 'applied'), o.created_at
FROM txn_order o
JOIN txn_discount d ON d.from_coupon_id = o.coupon_id
JOIN txn_discount_code dc ON dc.discount_id = d.id
WHERE o.status IN ('paid', 'refunded');

INSERT INTO txn_order_discount (order_id, discount_id, redemption_id, amount_inr, amount_usd)
SELECT o.id, d.id, r.id, o.discount_inr, o.discount_usd
FROM txn_order o
JOIN txn_discount d ON d.from_coupon_id = o.coupon_id
LEFT JOIN txn_discount_redemption r ON r.order_id = o.id AND r.discount_id = d.id;

UPDATE txn_discount_code dc
JOIN (SELECT code_id, COUNT(*) AS uses FROM txn_discount_redemption WHERE status = 'applied' GROUP BY code_id) u
  ON u.code_id = dc.id
SET dc.times_used = LEAST(u.uses, COALESCE(dc.max_uses, u.uses));

ALTER TABLE txn_discount DROP COLUMN from_coupon_id;

-- Now nothing refers to the coupon tables.
ALTER TABLE txn_order DROP FOREIGN KEY fk_order_coupon;

ALTER TABLE txn_order DROP COLUMN coupon_id;

DROP TABLE txn_coupon_account;

DROP TABLE txn_coupon_item;

DROP TABLE txn_coupon;
