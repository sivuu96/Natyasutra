-- Five order statuses (review, 2026-12-12): Waiting for payment, Paid, Refunded, Payment failed and
-- Not paid. 'at_gateway' meant the same as 'initiated' to the admin (the payment record keeps the
-- gateway's own steps), and 'cancelled' the same as 'abandoned': a checkout never paid and closed.
-- log_order_status keeps the old steps as they happened.

UPDATE txn_order SET status = 'initiated' WHERE status = 'at_gateway';
UPDATE txn_order SET status = 'abandoned' WHERE status = 'cancelled';
ALTER TABLE txn_order
  MODIFY status enum('initiated','paid','failed','refunded','abandoned') NOT NULL DEFAULT 'initiated';
