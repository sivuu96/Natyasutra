-- Bundles (2026-12-11). A collection (cnt_collection kind 'collection') holds classes. Given a price, it
-- is a bundle: a buyer gets each class in it, and the money is shared between the classes by a set
-- percentage per class. Each class's part is then split by that class's own revenue share (046).
--
-- cnt_membership.share_percent  The class's part of a bundle sale. All the classes of a bundle must
--                               add up to 100 before it can be sold. NULL outside bundles.
-- rev_revenue_line.item_id      The class in a bundle that a line is for (NULL for a sale of one item:
--                               the order line says what it is).
-- rev_revenue_line.item_percent The class's part of the bundle that the line used, so it never moves.

ALTER TABLE cnt_membership
  ADD COLUMN share_percent DECIMAL(6,3) NULL AFTER display_order,
  ADD CONSTRAINT ck_membership_share CHECK (share_percent IS NULL OR (share_percent >= 0 AND share_percent <= 100));

ALTER TABLE rev_revenue_line
  ADD COLUMN item_id BIGINT UNSIGNED NULL AFTER entry_id,
  ADD COLUMN item_percent DECIMAL(6,3) NULL AFTER item_id,
  ADD KEY ix_revline_item (item_id),
  ADD CONSTRAINT fk_revline_item FOREIGN KEY (item_id) REFERENCES cnt_item (id);
