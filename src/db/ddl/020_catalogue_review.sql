-- 020_catalogue_review.sql: the first catalogue review (2026-12-06).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- cnt_collection   kind 'video_playlist': a group of free videos (YouTube). No dance class is free;
--                  what the old site called free classes are free video playlists. A playlist sits
--                  in a section (area_id), like a class.
--                  audio_download_after_days: this class's own wait before a buyer can download its
--                  practice audio. Empty means the section's default.
--                  trailer_item_id goes: a class can have several trailers. A class is always paid
--                  and its lessons are on Vimeo; its only free part is its trailers, which are its
--                  YouTube videos (cnt_membership.is_preview, kept in step with the video's source).
-- dim_class_area   audio_download_after_days: the section's default wait (14 days, the usual rule).
--                  "Culture classes" is named "Culture": its items are videos, not classes.
-- usr_contributors profile_status and published_from: a teacher's or artist's page on the site is
--                  published like everything else, apart from whether they can be credited (status).

ALTER TABLE cnt_collection
  MODIFY kind ENUM('programme','album','playlist','gallery','collection','project','category','video_playlist') NOT NULL,
  ADD COLUMN audio_download_after_days SMALLINT UNSIGNED NULL AFTER venue,
  DROP FOREIGN KEY fk_coll_trailer;

ALTER TABLE cnt_collection
  DROP INDEX uq_coll_trailer,
  DROP COLUMN trailer_item_id;

ALTER TABLE dim_class_area
  ADD COLUMN audio_download_after_days SMALLINT UNSIGNED NOT NULL DEFAULT 14 AFTER category_label;

UPDATE dim_class_area SET label = 'Culture' WHERE code = 'culture';

ALTER TABLE usr_contributors
  ADD COLUMN profile_status ENUM('draft','published') NOT NULL DEFAULT 'draft' AFTER status,
  ADD COLUMN published_from DATETIME NULL AFTER profile_status;
