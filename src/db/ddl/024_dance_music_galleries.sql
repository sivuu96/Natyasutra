-- 024_dance_music_galleries.sql: the business's fourth round of review (2026-12-07).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- NatyaSutra is first Dance and Music; the admin's sidebar and Home follow that (no schema change).
--
-- cnt_collection      Galleries become two: the Photo gallery and the Video gallery, each made of
--                     sections (one collection each, such as "Kerala Folk Art Forms"), each section
--                     holding photos, or videos, with a title and a description. kind 'gallery' is
--                     split into 'photo_gallery' (the old tb_pgallery) and 'video_gallery' (the old
--                     tb_vgallery). sort_order is a section's place on its gallery page (lower first),
--                     as the old site's display_order; it is copied by db/catalogue_review.py.
-- cnt_media           A video can be an Instagram reel ('instagram'): the old video gallery had six.
-- dim_category        A music category (Classical, Veena Recital, Malayalam...) is a page of the site
--                     with its own address and search-engine text, as on the old site
--                     (tb_music_category.filename, meta_title, meta_description).
-- cnt_site_page       The two gallery pages.

ALTER TABLE cnt_collection
  MODIFY kind ENUM('programme','album','playlist','gallery','collection','project','category','video_playlist',
                   'photo_gallery','video_gallery') NOT NULL;

UPDATE cnt_collection c JOIN cnt_item i ON i.id = c.item_id
   SET c.kind = 'video_gallery'
 WHERE c.kind = 'gallery' AND i.legacy_table = 'tb_vgallery';

UPDATE cnt_collection c
   SET c.kind = 'video_gallery'
 WHERE c.kind = 'gallery'
   AND EXISTS (SELECT 1 FROM cnt_membership m JOIN cnt_media md ON md.item_id = m.item_id
                WHERE m.collection_item_id = c.item_id AND md.media_type = 'video');

UPDATE cnt_collection SET kind = 'photo_gallery' WHERE kind = 'gallery';

ALTER TABLE cnt_collection
  MODIFY kind ENUM('programme','album','playlist','collection','project','category','video_playlist',
                   'photo_gallery','video_gallery') NOT NULL,
  ADD COLUMN sort_order SMALLINT UNSIGNED NULL AFTER max_participants;

ALTER TABLE cnt_media
  MODIFY source ENUM('upload','youtube','vimeo','embed','external','instagram') NOT NULL;

ALTER TABLE dim_category
  ADD COLUMN slug VARCHAR(190) NULL AFTER description,
  ADD COLUMN meta_title VARCHAR(255) NULL AFTER slug,
  ADD COLUMN meta_description VARCHAR(500) NULL AFTER meta_title,
  ADD COLUMN share_image_key VARCHAR(500) NULL AFTER meta_description;

INSERT INTO cnt_site_page (path, name, sort_order) VALUES
  ('/photo-gallery', 'Photo gallery', 12),
  ('/video-gallery', 'Video gallery', 13);
