-- 036_drop_page_copies.sql: removes what the second review's fold copied, now that 035 has brought the Gita
-- Govinda pages back as pages (decided 2026-12-10). Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- The copies were made onto the pages just under Epic, from the pages below them, so only those are looked at:
-- a page's own text, pictures and videos are never touched. Only exact copies go. Anything an editor has changed since stays, so no one's work is lost:
--   1. The sub-pages' text, copied into the 3 long articles (Introduction, The Content Structure, Kathak
--      Rendition) as headings: a heading goes when its text is still the same as a page's own text.
--   2. The sub-pages' videos and pictures, copied onto those 3: a link goes when the same picture or video is
--      still on one of the pages it came from.
--   3. The 3 long articles' places in the Gita Govinda collection (the pages belong to it through Epic now).
--   4. The Epic page's text, copied into the Gita Govinda collection's introduction (emptied, as the business
--      chose): it goes if it is still the same as Epic's.
--   5. The article rows of the pages: a page is not an article.
--   6. cnt_article.parent_item_id: it held this tree, and pages hold it now. Articles are a flat list.
--   7. The helper table of 035.

DELETE s FROM cnt_content_section s
JOIN dim_section_type st ON st.id = s.section_type_id AND st.code = 'extra'
JOIN cnt_item host ON host.id = s.item_id AND host.kind = 'page' AND host.legacy_table = 'tb_pages'
JOIN cnt_page hp ON hp.item_id = host.id
JOIN cnt_page hparent ON hparent.item_id = hp.parent_item_id AND hparent.parent_item_id IS NULL
JOIN cnt_content_section own ON own.html_text = s.html_text AND own.item_id <> s.item_id
JOIN dim_section_type ot ON ot.id = own.section_type_id AND ot.code = 'description'
JOIN cnt_page op ON op.item_id = own.item_id
JOIN cnt_page oparent ON oparent.item_id = op.parent_item_id AND oparent.parent_item_id IS NOT NULL;

DELETE im FROM cnt_item_media im
JOIN cnt_item host ON host.id = im.item_id AND host.kind = 'page' AND host.legacy_table = 'tb_pages'
JOIN cnt_page hp ON hp.item_id = host.id
JOIN cnt_page hparent ON hparent.item_id = hp.parent_item_id AND hparent.parent_item_id IS NULL
JOIN cnt_item_media own ON own.media_id = im.media_id AND own.item_id <> im.item_id
JOIN cnt_page op ON op.item_id = own.item_id
JOIN cnt_page oparent ON oparent.item_id = op.parent_item_id AND oparent.parent_item_id IS NOT NULL
WHERE im.role IN ('video', 'gallery') AND own.role IN ('video', 'cover');

DELETE m FROM cnt_membership m
JOIN cnt_item i ON i.id = m.item_id AND i.kind = 'page';

DELETE s FROM cnt_content_section s
JOIN dim_section_type st ON st.id = s.section_type_id AND st.code = 'description'
JOIN cnt_page top ON top.collection_item_id = s.item_id AND top.parent_item_id IS NULL
JOIN cnt_content_section own ON own.item_id = top.item_id AND own.section_type_id = s.section_type_id
  AND own.html_text = s.html_text;

DELETE a FROM cnt_article a
JOIN cnt_item i ON i.id = a.item_id AND i.kind = 'page';

ALTER TABLE cnt_article DROP FOREIGN KEY fk_article_parent;

ALTER TABLE cnt_article DROP COLUMN parent_item_id;

DROP TABLE tmp_old_page_tree;
