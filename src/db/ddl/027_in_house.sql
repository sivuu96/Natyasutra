-- 027_in_house.sql: the platform's own production credit (2026-12-08).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- usr_contributors is_in_house: the person is the platform itself, credited as the producer of its own
--                  documentaries, classes and albums. On the old site that was "Invis" (a guru and a
--                  music artist, both id 20), the guru on 25 items, the artist on 10 albums and the
--                  whole guru's share on their split settings, always worked out as 0. Decided by the
--                  business: keep the credits, never owe it money (its share stays with the platform)
--                  and keep it off the site's artists list.

ALTER TABLE usr_contributors
  ADD COLUMN is_in_house TINYINT(1) NOT NULL DEFAULT 0 AFTER shares_from;
