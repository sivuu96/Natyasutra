-- 029_refunds.sql: each refund kept with its own date, reason and reference (2026-12-09).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- Until now a refund only added to txn_order.refunded_inr / refunded_usd, so it had no date of its own
-- and reports counted it in the month the order was placed. Now every refund is a row here: the amount
-- in the order's currency, when it was recorded, why (required, review of 2026-12-09), the gateway's or
-- bank's refund reference, and who recorded it. txn_order.refunded_* stay as the running total.
--
-- Refunds recorded before this file get one row per order, for the whole amount refunded so far,
-- dated when the order became refunded (its status history), else when the order last changed.

CREATE TABLE txn_refund (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id      BIGINT UNSIGNED NOT NULL,
  amount        DECIMAL(10,2) NOT NULL,
  currency      CHAR(3) NOT NULL,
  reason        VARCHAR(500) NOT NULL,
  reference     VARCHAR(100) NULL,                    -- the gateway's or bank's refund reference
  took_access   TINYINT(1) NOT NULL DEFAULT 0,        -- access was taken away with this refund
  actor_id      BIGINT UNSIGNED NULL,                 -- NULL for refunds from the old site
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_refund_created (created_at),
  KEY ix_refund_order (order_id),
  CONSTRAINT fk_refund_order FOREIGN KEY (order_id) REFERENCES txn_order (id),
  CONSTRAINT fk_refund_actor FOREIGN KEY (actor_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO txn_refund (order_id, amount, currency, reason, created_at)
SELECT o.id,
       CASE WHEN o.currency = 'USD' THEN o.refunded_usd ELSE o.refunded_inr END,
       o.currency,
       'Recorded before refunds kept their own reason',
       COALESCE((SELECT MAX(l.created_at) FROM log_order_status l
                  WHERE l.order_id = o.id AND l.to_status = 'refunded'), o.updated_at, o.created_at)
  FROM txn_order o
 WHERE (CASE WHEN o.currency = 'USD' THEN COALESCE(o.refunded_usd, 0) ELSE o.refunded_inr END) > 0;
