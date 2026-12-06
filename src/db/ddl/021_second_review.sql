-- 021_second_review.sql: the second catalogue review (2026-12-06).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- cnt_content_section  heading_level: 1 is a section heading, 2 a smaller heading under the one
--                      before it. The old site's long pages (Gita Govinda) had sub-pages with their
--                      own sub-pages; they become one article with headings and sub-headings.
-- cnt_latest           the hand-picked Latest list on the website: classes, workshops and webinars,
--                      in the order chosen, each until an optional date. It replaces the old site's
--                      tb_whatsnew_home (kept in cms_archive_whatsnew_home).

ALTER TABLE cnt_content_section
  ADD COLUMN heading_level TINYINT UNSIGNED NOT NULL DEFAULT 1 AFTER title;

CREATE TABLE cnt_latest (
  item_id        BIGINT UNSIGNED NOT NULL,
  display_order  SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  show_until     DATETIME NULL,                 -- India time; empty means until it is taken out
  added_by       BIGINT UNSIGNED NULL,
  added_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (item_id),
  KEY ix_latest_order (display_order),
  CONSTRAINT fk_latest_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_latest_added_by FOREIGN KEY (added_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
