-- 017_media_roles.sql: more ways a media file can be attached to an item.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
-- cnt_item_media.role said where an image is used (cover, banner and so on) and held the audio
-- attached to a video. The legacy data also attaches:
--   video    a video shown with an item that is not a collection: a product's demo, a page's YouTube link
--   trailer  a video's own trailer (tb_video.trailor_video_embed_code, 354 videos)
--   gallery  an extra image shown on an item's page, such as the mudra image on a dance-form page
-- MODIFY keeps every existing value, so no row changes.

ALTER TABLE cnt_item_media
  MODIFY role ENUM('cover','thumbnail','share','banner','home','profile','audio','video','trailer','gallery') NOT NULL;
