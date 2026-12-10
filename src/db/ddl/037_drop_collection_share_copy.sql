-- 037_drop_collection_share_copy.sql: the Gita Govinda collection's share picture was a copy of the Epic page's
-- (home.jpg), made by the 6 December fold. Epic is its own page again (035), so the copy goes, as the business
-- chose (2026-12-10). Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- Only a copy goes: a collection's picture that is the very same picture as its top page's, in the same role.
-- The picture itself stays on the Epic page.

DELETE im FROM cnt_item_media im
JOIN cnt_page top ON top.collection_item_id = im.item_id AND top.parent_item_id IS NULL
JOIN cnt_item_media own ON own.item_id = top.item_id AND own.media_id = im.media_id AND own.role = im.role
WHERE im.role = 'share';
