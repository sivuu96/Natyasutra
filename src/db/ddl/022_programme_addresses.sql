-- 022_programme_addresses.sql: art forms and programmes get their own pages in the admin (2026-12-07).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- dim_level  slug: the programme's web address, such as beginners-course or master-class. The old
--            site had a page per programme (tb_level.filename); the address is kept so old links
--            keep working when the public site is built. NULL for a programme with no page yet.
--
-- Art forms need no new column: an art form is a dim_category row (domain 'dance') and its page is
-- the cnt_collection of kind 'category' that points at it.

ALTER TABLE dim_level
  ADD COLUMN slug VARCHAR(120) NULL AFTER label,
  ADD UNIQUE KEY uq_level_slug (slug);
