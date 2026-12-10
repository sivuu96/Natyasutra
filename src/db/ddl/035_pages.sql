-- 035_pages.sql: Pages, a part of the site of their own, apart from articles. Decided 2026-12-10.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- Articles are news: Latest updates and Media coverage. Pages are the site's own long reading, in a tree: a page
-- can sit under another page, in an order, and a top page can belong to a collection or project. The old site's
-- Gita Govinda pages (tb_pages, 36 of them under "Epic", up to four levels deep) are such a tree; each had its own
-- address, such as gita-govinda/epic/theme, kept as the page's slug.
--
-- The second review (6 December) folded that tree into 3 long articles and marked the rest deleted. This brings
-- the tree back: the 36 pages become pages again, with their parents and the old order (by old id, as the old
-- site listed them), live as they were, and Epic belongs to the Gita Govinda collection. Their own text,
-- pictures, videos and SEO were never removed. 036 removes the copies the fold made, and the helper table
-- tmp_old_page_tree (the old tree: old page, its parent, its place).
-- "Women in Ramayana" (old page 37, on its own) stays an article (Media coverage), as the business chose.
-- On a new database this changes nothing: migrate_legacy.py loads the pages as pages.

ALTER TABLE cnt_item MODIFY kind ENUM('collection','media','article','product','page') NOT NULL;

CREATE TABLE cnt_page (
  item_id             BIGINT UNSIGNED NOT NULL,
  parent_item_id      BIGINT UNSIGNED NULL,          -- the page it sits under; NULL for a top page
  collection_item_id  BIGINT UNSIGNED NULL,          -- top pages: the collection or project it belongs to
  display_order       SMALLINT UNSIGNED NOT NULL DEFAULT 0,  -- among the pages under the same parent
  PRIMARY KEY (item_id),
  KEY ix_page_parent (parent_item_id, display_order),
  KEY ix_page_collection (collection_item_id),
  CONSTRAINT fk_page_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_page_parent FOREIGN KEY (parent_item_id) REFERENCES cnt_page (item_id),
  CONSTRAINT fk_page_collection FOREIGN KEY (collection_item_id) REFERENCES cnt_collection (item_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE tmp_old_page_tree (
  old_id      INT NOT NULL,
  old_parent  INT NULL,
  position    SMALLINT UNSIGNED NOT NULL,
  PRIMARY KEY (old_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO tmp_old_page_tree (old_id, old_parent, position)
  SELECT 1 AS old_id, NULL AS old_parent, 1 AS position
  UNION ALL SELECT 2, 1, 1
  UNION ALL SELECT 3, 2, 1
  UNION ALL SELECT 4, 3, 1
  UNION ALL SELECT 5, 3, 2
  UNION ALL SELECT 6, 3, 3
  UNION ALL SELECT 7, 3, 4
  UNION ALL SELECT 8, 2, 2
  UNION ALL SELECT 9, 8, 1
  UNION ALL SELECT 10, 8, 2
  UNION ALL SELECT 11, 8, 3
  UNION ALL SELECT 12, 8, 4
  UNION ALL SELECT 13, 8, 5
  UNION ALL SELECT 14, 3, 5
  UNION ALL SELECT 15, 3, 6
  UNION ALL SELECT 16, 3, 7
  UNION ALL SELECT 17, 3, 8
  UNION ALL SELECT 18, 3, 9
  UNION ALL SELECT 19, 3, 10
  UNION ALL SELECT 20, 1, 2
  UNION ALL SELECT 21, 20, 1
  UNION ALL SELECT 22, 20, 2
  UNION ALL SELECT 23, 20, 3
  UNION ALL SELECT 24, 20, 4
  UNION ALL SELECT 25, 20, 5
  UNION ALL SELECT 26, 25, 1
  UNION ALL SELECT 27, 25, 2
  UNION ALL SELECT 28, 25, 3
  UNION ALL SELECT 29, 25, 4
  UNION ALL SELECT 30, 25, 5
  UNION ALL SELECT 31, 20, 6
  UNION ALL SELECT 32, 1, 3
  UNION ALL SELECT 33, 32, 1
  UNION ALL SELECT 34, 32, 2
  UNION ALL SELECT 35, 32, 3
  UNION ALL SELECT 36, 32, 4;

UPDATE cnt_item i
JOIN tmp_old_page_tree t ON i.legacy_table = 'tb_pages' AND i.legacy_id = t.old_id
SET i.kind = 'page',
    i.status = IF(i.deleted_at IS NOT NULL AND i.status = 'archived', 'published', i.status),
    i.deleted_at = NULL;

INSERT INTO cnt_page (item_id, parent_item_id, collection_item_id, display_order)
SELECT i.id, NULL,
       (SELECT c.id FROM cnt_item c WHERE c.legacy_table = 'tb_collection' AND c.legacy_id = 1 AND c.kind = 'collection'
         AND c.deleted_at IS NULL LIMIT 1),
       t.position
FROM tmp_old_page_tree t
JOIN cnt_item i ON i.legacy_table = 'tb_pages' AND i.legacy_id = t.old_id AND i.kind = 'page'
WHERE t.old_parent IS NULL
ORDER BY t.old_id;

INSERT INTO cnt_page (item_id, parent_item_id, collection_item_id, display_order)
SELECT i.id, NULL, NULL, t.position
FROM tmp_old_page_tree t
JOIN cnt_item i ON i.legacy_table = 'tb_pages' AND i.legacy_id = t.old_id AND i.kind = 'page'
WHERE t.old_parent IS NOT NULL
ORDER BY t.old_id;

UPDATE cnt_page pg
JOIN cnt_item i ON i.id = pg.item_id AND i.legacy_table = 'tb_pages'
JOIN tmp_old_page_tree t ON t.old_id = i.legacy_id
JOIN cnt_item parent ON parent.legacy_table = 'tb_pages' AND parent.legacy_id = t.old_parent AND parent.kind = 'page'
SET pg.parent_item_id = parent.id;

UPDATE cnt_article a
JOIN cnt_item i ON i.id = a.item_id AND i.kind = 'page'
SET a.parent_item_id = NULL;

