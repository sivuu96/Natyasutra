-- 018_class_sections.sql: class sections (dance, music, culture and any added later), workshops, and
-- categories that a new section can bring with it.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- dim_class_area   One row per section of classes the admin shows: Dance classes, Music classes,
--                  Culture classes. A superadmin adds a section in Settings > Lists; it appears in
--                  the sidebar with no code change. category_domain says which categories its classes
--                  use (dance forms for dance, music styles for music), and category_label names them.
-- cnt_collection   A class (kind 'programme') now says which section it is in (area_id), whether it
--                  is a class, a workshop or a webinar (format), how a workshop is attended
--                  (delivery_mode) and where (venue). Workshops and webinars are listed in their own
--                  section, filtered by mode, section and dates.
-- dim_category     domain was a fixed list. It becomes text so a new section can use its own kind of
--                  category (culture topics today). MODIFY keeps every existing value.

CREATE TABLE dim_class_area (
  id               SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code             VARCHAR(40) NOT NULL,
  label            VARCHAR(80) NOT NULL,
  short_label      VARCHAR(40) NOT NULL,
  category_domain  VARCHAR(30) NOT NULL,
  category_label   VARCHAR(40) NOT NULL DEFAULT 'Category',
  sort_order       SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  is_active        TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_class_area_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO dim_class_area (code, label, short_label, category_domain, category_label, sort_order) VALUES
  ('dance',   'Dance classes',   'Dance',   'dance',   'Dance form',  1),
  ('music',   'Music classes',   'Music',   'music',   'Music style', 2),
  ('culture', 'Culture classes', 'Culture', 'culture', 'Topic',       3);

ALTER TABLE dim_category
  MODIFY domain VARCHAR(30) NOT NULL;

ALTER TABLE cnt_collection
  ADD COLUMN area_id SMALLINT UNSIGNED NULL AFTER kind,
  ADD COLUMN format ENUM('class','workshop','webinar') NOT NULL DEFAULT 'class' AFTER area_id,
  ADD COLUMN delivery_mode ENUM('online','in_person','hybrid') NULL AFTER format,
  ADD COLUMN venue VARCHAR(255) NULL AFTER delivery_mode,
  ADD KEY ix_coll_area_format (area_id, format),
  ADD CONSTRAINT fk_coll_area FOREIGN KEY (area_id) REFERENCES dim_class_area (id);
