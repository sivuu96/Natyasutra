-- 028_workshop_tickets.sql: a workshop's price is a ticket (2026-12-09).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- cnt_price access_model 'ticket': pay to attend a workshop or webinar. The ticket gives its live
--            sessions, and its recordings for validity_value validity_unit after the workshop ends
--            (counted from the day of buying when bought after it ended). validity_unit 'lifetime'
--            keeps the recordings for life. Decided by the business, review of 2026-12-08.
--
-- The old site priced 9 workshops as a package of "0 days" (valid_type 0, valid_days 0): a ticket to
-- the live event. The first load read 0 days as an error and kept those prices switched off, so the
-- admin said "No price yet". Below they become tickets, recordings kept for life (business choice),
-- and are switched on where the workshop has no other price on. All 9 were public (status 1) on the
-- old site. On a database loaded after this file, db/class_sections.py does the same at load time,
-- so the update below then finds nothing.

ALTER TABLE cnt_price
  MODIFY COLUMN access_model ENUM('free','purchase','subscription','ticket') NOT NULL;

UPDATE cnt_price p
  JOIN cnt_collection c ON c.item_id = p.item_id
   SET p.access_model = 'ticket', p.validity_value = NULL, p.validity_unit = 'lifetime'
 WHERE p.legacy_table = 'tb_cost_package' AND p.access_model = 'subscription' AND p.price_kind = 'fresh'
   AND p.validity_value IS NULL AND p.validity_unit IS NULL AND p.valid_to IS NULL AND p.price_inr > 0
   AND c.kind = 'programme' AND c.format IN ('workshop', 'webinar');

UPDATE cnt_price p
  JOIN (SELECT t.id FROM (
          SELECT p2.id FROM cnt_price p2
           WHERE p2.access_model = 'ticket' AND p2.legacy_table = 'tb_cost_package' AND p2.is_active = 0
             AND p2.valid_to IS NULL
             AND NOT EXISTS (SELECT 1 FROM cnt_price on_now WHERE on_now.item_id = p2.item_id
                              AND on_now.is_active = 1 AND on_now.price_kind = 'fresh')) t) pick ON pick.id = p.id
   SET p.is_active = 1;
