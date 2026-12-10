-- Eighth review (2026-12-10).
-- usr_contributors.deleted_at  An artist deleted in the admin: gone from the admin lists and the site, the
--                              row kept with its history. Allowed only for an artist with no earnings,
--                              payouts, bank account or revenue split; their class credits are taken off.
ALTER TABLE usr_contributors
  ADD COLUMN deleted_at DATETIME NULL AFTER merged_into_id;
