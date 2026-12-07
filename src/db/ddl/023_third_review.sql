-- 023_third_review.sql: the business's third round of review (2026-12-07).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- dim_class_area      The 'culture' section is renamed Beyond Dance: it holds Indian heritage, Ayurveda,
--                     music videos and nature (afforestation), so "Culture" no longer fits. Its code
--                     stays 'culture'.
-- cnt_latest          Latest is no longer a hand-ordered list: "Show in Latest" is a tick box on each
--                     class, workshop and music album, and the site lists them newest first, by
--                     added_at (when it was ticked, or first published while ticked). display_order
--                     goes; the order chosen so far is kept by giving each entry a time in that order.
-- SEO                 The title and description search engines show, and the picture shown when a page
--                     is shared, for every page of the site:
--   usr_contributor_profiles  a guru's or artist's page (share_image_key already exists).
--   dim_level                 a programme's page. Its description becomes rich text, so it grows.
--   cnt_site_page             pages that are not one item or person: Home, Dance classes, Workshops...
--                             Addresses are the public site's; the team can add more.

UPDATE dim_class_area SET label = 'Beyond Dance', short_label = 'Beyond Dance'
 WHERE code = 'culture' AND label = 'Culture';

UPDATE cnt_latest SET added_at = TIMESTAMP('2026-12-07 00:00:00') - INTERVAL display_order MINUTE;
ALTER TABLE cnt_latest
  DROP INDEX ix_latest_order,
  DROP COLUMN display_order,
  ADD KEY ix_latest_added (added_at);

ALTER TABLE usr_contributor_profiles
  ADD COLUMN meta_title VARCHAR(255) NULL AFTER short_bio,
  ADD COLUMN meta_description VARCHAR(500) NULL AFTER meta_title;

ALTER TABLE dim_level
  MODIFY COLUMN description TEXT NULL,
  ADD COLUMN meta_title VARCHAR(255) NULL AFTER description,
  ADD COLUMN meta_description VARCHAR(500) NULL AFTER meta_title,
  ADD COLUMN share_image_key VARCHAR(500) NULL AFTER meta_description;

CREATE TABLE cnt_site_page (
  id                SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  path              VARCHAR(190) NOT NULL,       -- the page's address on the site, such as / or /gurus
  name              VARCHAR(120) NOT NULL,
  meta_title        VARCHAR(255) NULL,
  meta_description  VARCHAR(500) NULL,
  share_image_key   VARCHAR(500) NULL,           -- a link to the picture shown when the page is shared
  sort_order        SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  updated_by        BIGINT UNSIGNED NULL,
  updated_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_site_page_path (path),
  CONSTRAINT fk_site_page_updated_by FOREIGN KEY (updated_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO cnt_site_page (path, name, sort_order) VALUES
  ('/', 'Home', 1),
  ('/dance-classes', 'Dance classes', 2),
  ('/beyond-dance', 'Beyond Dance', 3),
  ('/workshops', 'Workshops', 4),
  ('/free', 'Free', 5),
  ('/music', 'Music', 6),
  ('/gurus', 'Gurus', 7),
  ('/shop', 'Shop', 8),
  ('/latest', 'Latest', 9),
  ('/about', 'About us', 10),
  ('/contact', 'Contact us', 11);
