-- Content. Everything published: items (classes, albums, articles, pages, media), their collections, prices, tags, pictures, people and the change log.
-- Part of the baseline schema written by db/tools/make_baseline.py on 2026-12-11. A note marked (NNN_name.sql) is from that older file, in git under the tag
-- before-squash.

-- Eighth review (2026-12-10).
-- cnt_art_form_quote  An art form page's quotes: one per artist of that art form, with the picture shown
--                     beside it. On the site, the quote and the picture change together, one artist after
--                     another, in display_order. Set on the art form's Artists tab. picture_key is a
--                     stored picture or a link; empty means the artist's profile photo. Only artists whose
--                     main art form it is (usr_contributor_area) are shown; a row stays if that changes.
CREATE TABLE cnt_art_form_quote (
  category_id smallint unsigned NOT NULL,
  contributor_id bigint unsigned NOT NULL,
  quote_text varchar(1000) NOT NULL,
  picture_key varchar(500) DEFAULT NULL,
  display_order smallint unsigned NOT NULL DEFAULT '0',
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by bigint unsigned DEFAULT NULL,
  PRIMARY KEY (category_id,contributor_id),
  KEY ix_art_form_quote_contributor (contributor_id),
  KEY fk_art_form_quote_updated_by (updated_by),
  CONSTRAINT fk_art_form_quote_category FOREIGN KEY (category_id) REFERENCES dim_category (id),
  CONSTRAINT fk_art_form_quote_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_art_form_quote_updated_by FOREIGN KEY (updated_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE cnt_item (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  kind enum('collection','media','article','product','page') NOT NULL,
  slug varchar(190) NOT NULL,
  title varchar(255) NOT NULL,
  short_description varchar(500) DEFAULT NULL,
  status enum('draft','review','published','archived') NOT NULL DEFAULT 'draft',
  visibility enum('public','members','hidden') NOT NULL DEFAULT 'public',
  language_id smallint unsigned DEFAULT NULL,
  published_from datetime DEFAULT NULL,
  published_to datetime DEFAULT NULL,
  meta_title varchar(255) DEFAULT NULL,
  meta_description varchar(500) DEFAULT NULL,
  legacy_table varchar(40) DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_by bigint unsigned DEFAULT NULL,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by bigint unsigned DEFAULT NULL,
  deleted_at datetime DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_item_kind_slug (kind,slug),
  UNIQUE KEY uq_item_legacy (legacy_table,legacy_id),
  KEY ix_item_status (status,visibility,published_from),
  KEY fk_item_language (language_id),
  KEY fk_item_created_by (created_by),
  KEY fk_item_updated_by (updated_by),
  KEY ix_item_kind_updated (kind,updated_at),
  CONSTRAINT fk_item_created_by FOREIGN KEY (created_by) REFERENCES usr_accounts (id),
  CONSTRAINT fk_item_language FOREIGN KEY (language_id) REFERENCES dim_language (id),
  CONSTRAINT fk_item_updated_by FOREIGN KEY (updated_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE cnt_article (
  item_id bigint unsigned NOT NULL,
  article_type_id smallint unsigned DEFAULT NULL,
  source_name varchar(160) DEFAULT NULL,
  source_url varchar(500) DEFAULT NULL,
  published_on date DEFAULT NULL,
  read_minutes smallint unsigned DEFAULT NULL,
  related_item_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (item_id),
  KEY ix_article_related (related_item_id),
  KEY fk_article_type (article_type_id),
  CONSTRAINT fk_article_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_article_related FOREIGN KEY (related_item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_article_type FOREIGN KEY (article_type_id) REFERENCES dim_article_type (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE cnt_attribute (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  item_id bigint unsigned NOT NULL,
  attr_key_id smallint unsigned NOT NULL,
  value_str varchar(255) DEFAULT NULL,
  value_num decimal(12,2) DEFAULT NULL,
  value_bool tinyint(1) DEFAULT NULL,
  value_date date DEFAULT NULL,
  PRIMARY KEY (id),
  KEY ix_attr_str (attr_key_id,value_str),
  KEY ix_attr_num (attr_key_id,value_num),
  KEY ix_attr_item (item_id,attr_key_id),
  CONSTRAINT fk_attr_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_attr_key FOREIGN KEY (attr_key_id) REFERENCES dim_attribute_key (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- collection_item_id is the cnt_item id of the grouping (same id space as every item).
-- trailer_item_id is added after cnt_membership exists, because the two reference each other.
-- (020_catalogue_review.sql) 020_catalogue_review.sql: the first catalogue review (2026-12-06).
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
-- (024_dance_music_galleries.sql) 024_dance_music_galleries.sql: the business's fourth round of review (2026-12-07).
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
-- Columns:
--   category_id: kind = category only
CREATE TABLE cnt_collection (
  item_id bigint unsigned NOT NULL,
  kind enum('programme','album','playlist','collection','project','category','video_playlist','photo_gallery','video_gallery') NOT NULL,
  area_id smallint unsigned DEFAULT NULL,
  format enum('class','workshop','webinar') NOT NULL DEFAULT 'class',
  delivery_mode enum('online','in_person','hybrid') DEFAULT NULL,
  venue varchar(255) DEFAULT NULL,
  audio_download_after_days smallint unsigned DEFAULT NULL,
  parent_id bigint unsigned DEFAULT NULL,
  level_id smallint unsigned DEFAULT NULL,
  starts_at datetime DEFAULT NULL,
  ends_at datetime DEFAULT NULL,
  max_participants smallint unsigned DEFAULT NULL,
  sort_order smallint unsigned DEFAULT NULL,
  category_id smallint unsigned DEFAULT NULL,
  PRIMARY KEY (item_id),
  UNIQUE KEY uq_collection_category (category_id),
  KEY ix_coll_kind (kind),
  KEY fk_coll_parent (parent_id),
  KEY fk_coll_level (level_id),
  KEY ix_coll_area_format (area_id,format),
  CONSTRAINT fk_coll_area FOREIGN KEY (area_id) REFERENCES dim_class_area (id),
  CONSTRAINT fk_coll_category FOREIGN KEY (category_id) REFERENCES dim_category (id),
  CONSTRAINT fk_coll_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_coll_level FOREIGN KEY (level_id) REFERENCES dim_level (id),
  CONSTRAINT fk_coll_parent FOREIGN KEY (parent_id) REFERENCES cnt_collection (item_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- (021_second_review.sql) 021_second_review.sql: the second catalogue review (2026-12-06).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- cnt_content_section  heading_level: 1 is a section heading, 2 a smaller heading under the one
--                      before it. The old site's long pages (Gita Govinda) had sub-pages with their
--                      own sub-pages; they become one article with headings and sub-headings.
-- cnt_latest           the hand-picked Latest list on the website: classes, workshops and webinars,
--                      in the order chosen, each until an optional date. It replaces the old site's
--                      tb_whatsnew_home (kept in cms_archive_whatsnew_home).
-- Columns:
--   html_text: canonical, sanitised on write and on output
--   markdown_text: derived from html_text
CREATE TABLE cnt_content_section (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  item_id bigint unsigned NOT NULL,
  section_type_id smallint unsigned NOT NULL,
  title varchar(255) DEFAULT NULL,
  heading_level tinyint unsigned NOT NULL DEFAULT '1',
  html_text mediumtext NOT NULL,
  markdown_text mediumtext,
  display_order smallint unsigned NOT NULL DEFAULT '0',
  PRIMARY KEY (id),
  UNIQUE KEY uq_section_position (item_id,section_type_id,display_order),
  KEY fk_section_type (section_type_id),
  CONSTRAINT fk_section_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_section_type FOREIGN KEY (section_type_id) REFERENCES dim_section_type (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE cnt_item_category (
  item_id bigint unsigned NOT NULL,
  category_id smallint unsigned NOT NULL,
  is_primary tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (item_id,category_id),
  KEY ix_icat_category (category_id),
  CONSTRAINT fk_icat_category FOREIGN KEY (category_id) REFERENCES dim_category (id),
  CONSTRAINT fk_icat_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE cnt_item_contributor (
  item_id bigint unsigned NOT NULL,
  contributor_id bigint unsigned NOT NULL,
  role_id smallint unsigned NOT NULL,
  display_order smallint unsigned NOT NULL DEFAULT '0',
  PRIMARY KEY (item_id,contributor_id,role_id),
  KEY ix_ic_contributor (contributor_id),
  KEY fk_ic_role (role_id),
  CONSTRAINT fk_ic_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_ic_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_ic_role FOREIGN KEY (role_id) REFERENCES dim_contributor_role (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE cnt_media (
  item_id bigint unsigned NOT NULL,
  media_type enum('video','track','photo','document','audio') NOT NULL,
  source enum('upload','youtube','vimeo','embed','external','instagram') NOT NULL,
  external_ref varchar(500) DEFAULT NULL,
  storage_key varchar(500) DEFAULT NULL,
  mime_type varchar(100) DEFAULT NULL,
  bytes bigint unsigned DEFAULT NULL,
  checksum_sha256 char(64) DEFAULT NULL,
  width smallint unsigned DEFAULT NULL,
  height smallint unsigned DEFAULT NULL,
  duration_s int unsigned DEFAULT NULL,
  alt_text varchar(255) DEFAULT NULL,
  track_type_id smallint unsigned DEFAULT NULL,
  PRIMARY KEY (item_id),
  KEY ix_media_type (media_type),
  KEY ix_media_checksum (checksum_sha256),
  KEY ix_media_track_type (track_type_id),
  CONSTRAINT fk_media_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_media_track_type FOREIGN KEY (track_type_id) REFERENCES dim_track_type (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- (017_media_roles.sql) 017_media_roles.sql: more ways a media file can be attached to an item.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
-- cnt_item_media.role said where an image is used (cover, banner and so on) and held the audio
-- attached to a video. The legacy data also attaches:
--   video    a video shown with an item that is not a collection: a product's demo, a page's YouTube link
--   trailer  a video's own trailer (tb_video.trailor_video_embed_code, 354 videos)
--   gallery  an extra image shown on an item's page, such as the mudra image on a dance-form page
-- MODIFY keeps every existing value, so no row changes.
CREATE TABLE cnt_item_media (
  item_id bigint unsigned NOT NULL,
  media_id bigint unsigned NOT NULL,
  role enum('cover','thumbnail','share','banner','home','profile','audio','video','trailer','gallery') NOT NULL,
  display_order smallint unsigned NOT NULL DEFAULT '0',
  PRIMARY KEY (item_id,media_id,role),
  KEY fk_im_media (media_id),
  CONSTRAINT fk_im_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_im_media FOREIGN KEY (media_id) REFERENCES cnt_media (item_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Rebuilt from eng_ events and ratings. Never the source of truth.
CREATE TABLE cnt_item_stats (
  item_id bigint unsigned NOT NULL,
  views_total int unsigned NOT NULL DEFAULT '0',
  views_30d int unsigned NOT NULL DEFAULT '0',
  clicks_30d int unsigned NOT NULL DEFAULT '0',
  purchases_30d int unsigned NOT NULL DEFAULT '0',
  ratings_count int unsigned NOT NULL DEFAULT '0',
  avg_rating decimal(3,2) DEFAULT NULL,
  refreshed_at datetime NOT NULL,
  PRIMARY KEY (item_id),
  CONSTRAINT fk_stats_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE cnt_item_subtitle (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  item_id bigint unsigned NOT NULL,
  position smallint unsigned NOT NULL,
  text varchar(255) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_subtitle_position (item_id,position),
  CONSTRAINT fk_subtitle_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE cnt_tag (
  id int unsigned NOT NULL AUTO_INCREMENT,
  slug varchar(80) NOT NULL,
  label varchar(120) NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_tag_slug (slug)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE cnt_item_tag (
  item_id bigint unsigned NOT NULL,
  tag_id int unsigned NOT NULL,
  PRIMARY KEY (item_id,tag_id),
  KEY ix_itag_tag (tag_id),
  CONSTRAINT fk_itag_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_itag_tag FOREIGN KEY (tag_id) REFERENCES cnt_tag (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   show_until: India time; empty means until it is taken out
CREATE TABLE cnt_latest (
  item_id bigint unsigned NOT NULL,
  show_until datetime DEFAULT NULL,
  added_by bigint unsigned DEFAULT NULL,
  added_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (item_id),
  KEY fk_latest_added_by (added_by),
  KEY ix_latest_added (added_at),
  CONSTRAINT fk_latest_added_by FOREIGN KEY (added_by) REFERENCES usr_accounts (id),
  CONSTRAINT fk_latest_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- (047_bundles.sql) Bundles (2026-12-11). A collection (cnt_collection kind 'collection') holds classes. Given a price, it
-- is a bundle: a buyer gets each class in it, and the money is shared between the classes by a set
-- percentage per class. Each class's part is then split by that class's own revenue share (046).
--
-- cnt_membership.share_percent  The class's part of a bundle sale. All the classes of a bundle must
--                               add up to 100 before it can be sold. NULL outside bundles.
-- rev_revenue_line.item_id      The class in a bundle that a line is for (NULL for a sale of one item:
--                               the order line says what it is).
-- rev_revenue_line.item_percent The class's part of the bundle that the line used, so it never moves.
CREATE TABLE cnt_membership (
  collection_item_id bigint unsigned NOT NULL,
  item_id bigint unsigned NOT NULL,
  is_preview tinyint(1) NOT NULL DEFAULT '0',
  display_order smallint unsigned NOT NULL DEFAULT '0',
  share_percent decimal(6,3) DEFAULT NULL,
  PRIMARY KEY (collection_item_id,item_id),
  KEY ix_member_item (item_id),
  CONSTRAINT fk_mem_coll FOREIGN KEY (collection_item_id) REFERENCES cnt_collection (item_id),
  CONSTRAINT fk_mem_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT ck_membership_share CHECK (((share_percent is null) or ((share_percent >= 0) and (share_percent <= 100))))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   parent_item_id: the page it sits under; NULL for a top page
--   collection_item_id: top pages: the collection or project it belongs to
--   display_order: among the pages under the same parent
CREATE TABLE cnt_page (
  item_id bigint unsigned NOT NULL,
  parent_item_id bigint unsigned DEFAULT NULL,
  collection_item_id bigint unsigned DEFAULT NULL,
  display_order smallint unsigned NOT NULL DEFAULT '0',
  PRIMARY KEY (item_id),
  KEY ix_page_parent (parent_item_id,display_order),
  KEY ix_page_collection (collection_item_id),
  CONSTRAINT fk_page_collection FOREIGN KEY (collection_item_id) REFERENCES cnt_collection (item_id),
  CONSTRAINT fk_page_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_page_parent FOREIGN KEY (parent_item_id) REFERENCES cnt_page (item_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- (028_workshop_tickets.sql) 028_workshop_tickets.sql: a workshop's price is a ticket (2026-12-09).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- cnt_price access_model 'ticket': pay to attend a workshop or webinar. The ticket gives its live
--            sessions, and its recordings for validity_value validity_unit after the workshop ends
--            (counted from the day of buying when bought after it ended). validity_unit 'lifetime'
--            keeps the recordings for life. Decided by the business, review of 2026-12-08.
--
-- The old site priced 9 workshops as a package of "0 days" (valid_type 0, valid_days 0): a ticket to
-- the live event. The first load read 0 days as an error and kept those prices switched off, so the
-- admin said "No price yet". Below they become tickets, recordings kept for life (business choice),
-- and are switched on where the workshop has no other price on. All 9 were public (status 1) on the
-- old site. On a database loaded after this file, db/class_sections.py does the same at load time,
-- so the update below then finds nothing.
-- Columns:
--   price_eur: unused until euro is supported
CREATE TABLE cnt_price (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  item_id bigint unsigned NOT NULL,
  access_model enum('free','purchase','subscription','ticket') NOT NULL,
  price_kind enum('fresh','renewal') NOT NULL DEFAULT 'fresh',
  price_inr decimal(10,2) NOT NULL DEFAULT '0.00',
  price_usd decimal(10,2) DEFAULT NULL,
  price_eur decimal(10,2) DEFAULT NULL,
  validity_value smallint unsigned DEFAULT NULL,
  validity_unit enum('days','months','years','lifetime') DEFAULT NULL,
  renew_before_days smallint unsigned DEFAULT NULL,
  valid_from datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  valid_to datetime DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_table varchar(40) DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_by bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_price_legacy (legacy_table,legacy_id),
  KEY ix_price_item (item_id,is_active,valid_from),
  KEY fk_price_created_by (created_by),
  CONSTRAINT fk_price_created_by FOREIGN KEY (created_by) REFERENCES usr_accounts (id),
  CONSTRAINT fk_price_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   path: the page's address on the site, such as / or /gurus
--   share_image_key: a link to the picture shown when the page is shared
CREATE TABLE cnt_site_page (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  path varchar(190) NOT NULL,
  name varchar(120) NOT NULL,
  meta_title varchar(255) DEFAULT NULL,
  meta_description varchar(500) DEFAULT NULL,
  share_image_key varchar(500) DEFAULT NULL,
  sort_order smallint unsigned NOT NULL DEFAULT '0',
  updated_by bigint unsigned DEFAULT NULL,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_site_page_path (path),
  KEY fk_site_page_updated_by (updated_by),
  CONSTRAINT fk_site_page_updated_by FOREIGN KEY (updated_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE dim_level_tag (
  level_id smallint unsigned NOT NULL,
  tag_id int unsigned NOT NULL,
  PRIMARY KEY (level_id,tag_id),
  KEY ix_level_tag_tag (tag_id),
  CONSTRAINT fk_level_tag_level FOREIGN KEY (level_id) REFERENCES dim_level (id),
  CONSTRAINT fk_level_tag_tag FOREIGN KEY (tag_id) REFERENCES cnt_tag (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE log_content_changes (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  item_id bigint unsigned NOT NULL,
  actor_account_id bigint unsigned NOT NULL,
  action enum('create','update','publish','unpublish','archive','delete','restore','migrate') NOT NULL,
  changed_fields json DEFAULT NULL,
  before_json json DEFAULT NULL,
  after_json json DEFAULT NULL,
  created_at datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  KEY ix_ccl_item (item_id,created_at),
  KEY ix_ccl_actor (actor_account_id,created_at),
  KEY ix_ccl_created (created_at),
  CONSTRAINT fk_ccl_actor FOREIGN KEY (actor_account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_ccl_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- A physical product is a cnt_item of kind 'product'. This table holds what only a product has.
-- Columns:
--   sku: legacy p_code, for example NS01/2021
CREATE TABLE prd_product (
  item_id bigint unsigned NOT NULL,
  sku varchar(40) NOT NULL,
  weight_g int unsigned DEFAULT NULL,
  length_mm int unsigned DEFAULT NULL,
  breadth_mm int unsigned DEFAULT NULL,
  height_mm int unsigned DEFAULT NULL,
  page_count smallint unsigned DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (item_id),
  UNIQUE KEY uq_product_sku (sku),
  UNIQUE KEY uq_product_legacy (legacy_id),
  CONSTRAINT fk_prdprod_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
