-- Old site archive. Copies of old-site tables that were not moved, kept for reference (no passwords and no IP addresses).
-- Part of the baseline schema written by db/tools/make_baseline.py on 2026-12-11. A note marked (NNN_name.sql) is from that older file, in git under the tag
-- before-squash.

-- tb_admin: the old admin logins. The superadmin and staff accounts are in usr_accounts (ADR-002).
-- Not kept: password, added_ip, last_updated_by_ip, deleted_by_ip.
CREATE TABLE cms_archive_admin (
  id int NOT NULL,
  name text,
  username text,
  user_type tinyint DEFAULT NULL COMMENT '1-Superadmin, 2-Director, 3-Accounts',
  email text,
  accessible_menus text,
  redirect_menu int DEFAULT NULL,
  status int DEFAULT NULL,
  added_on datetime DEFAULT NULL,
  added_by int DEFAULT NULL,
  last_updated_on datetime DEFAULT NULL,
  last_updated_by int DEFAULT NULL,
  deleted_on datetime DEFAULT NULL,
  deleted_by int DEFAULT NULL,
  archived_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- tb_banner: one banner, replaced by the page composer.
-- Not kept: added_ip, last_updated_by_ip, deleted_by_ip.
CREATE TABLE cms_archive_banner (
  id int NOT NULL,
  title text,
  sub_title text,
  sub_title_2 text,
  image text,
  web_banner_image text,
  from_date date DEFAULT NULL,
  to_date date DEFAULT NULL,
  destination_type tinyint DEFAULT NULL COMMENT '1-category, 2-Guru, 3-Class, 4-External Link',
  destination_id bigint DEFAULT NULL,
  destination_external_link text,
  destination_target tinyint DEFAULT NULL COMMENT '1-same tab, 2-new tab',
  display_type int DEFAULT NULL COMMENT '1-image,2-video',
  web_video_file text,
  video_file text,
  added_on datetime DEFAULT NULL,
  added_by bigint DEFAULT NULL,
  last_updated_on datetime DEFAULT NULL,
  last_updated_by bigint DEFAULT NULL,
  deleted_on datetime DEFAULT NULL,
  deleted_by bigint DEFAULT NULL,
  status tinyint DEFAULT NULL,
  archived_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- tb_common_settings: image size and format rules of the old admin.
CREATE TABLE cms_archive_common_settings (
  id int NOT NULL,
  type_id int DEFAULT NULL COMMENT '1-pgm banner, 2- pgm cover,3- video custom thumb,4-share image,5-Profile Image,6- Coupon Advertisment, 7- Banner image, 8- profile thumb image, 9- Latest updates image, 10- Dance form page image, 16 - artist profile, 18-home page thumb image for dance section, 30-Home page banner web image, 31-Home page banner mobile image, 32-Home page banner web video, 33-Home page banner mobile video',
  description text,
  size int DEFAULT NULL COMMENT 'in mb',
  width int DEFAULT NULL COMMENT 'in px',
  height int DEFAULT NULL COMMENT 'in px',
  file_format text,
  status int DEFAULT NULL,
  archived_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- tb_editor_images: empty in the dump, replaced by cnt_media.
-- Not kept: added_ip.
CREATE TABLE cms_archive_editor_images (
  id bigint NOT NULL,
  filename text,
  dimensions text,
  added_by int DEFAULT NULL,
  added_on datetime DEFAULT NULL,
  status int DEFAULT NULL,
  archived_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- tb_faq: empty in the dump.
-- Not kept: added_ip, last_updated_by_ip, deleted_by_ip.
CREATE TABLE cms_archive_faq (
  id int NOT NULL,
  programme_id int DEFAULT NULL,
  video_id int DEFAULT NULL,
  question text,
  answer text,
  status int DEFAULT NULL,
  added_on datetime DEFAULT NULL,
  added_by int DEFAULT NULL,
  last_updated_on datetime DEFAULT NULL,
  last_updated_by int DEFAULT NULL,
  deleted_on datetime DEFAULT NULL,
  deleted_by int DEFAULT NULL,
  archived_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- tb_menu: the old admin sidebar (ADR-002).
-- Not kept: added_by_ip, updated_by_ip, deleted_by_ip.
CREATE TABLE cms_archive_menu (
  id int NOT NULL,
  level tinyint DEFAULT NULL,
  name text,
  menu_session int DEFAULT NULL COMMENT '1=dance, 2=music',
  menu_type int DEFAULT NULL COMMENT '1-Reports, 2-Dance, 3-Music, 4-Products, 5-Culture, 6-Nature, 8-Events, 9-Students, 10-Galleries, 11-General',
  admin_view_name text,
  type tinyint DEFAULT NULL COMMENT '1=main menu, 2= child menu',
  parent_id int DEFAULT NULL COMMENT 'if its a submenu the parent id shows here',
  url text,
  fa_icon text,
  open_in int DEFAULT NULL COMMENT '1- same tab, 2- new tab',
  active_name text,
  status int DEFAULT NULL,
  display_order int DEFAULT NULL,
  added_on datetime DEFAULT NULL,
  added_by int DEFAULT NULL,
  updated_by int DEFAULT NULL,
  updated_on datetime DEFAULT NULL,
  deleted_on datetime DEFAULT NULL,
  deleted_by int DEFAULT NULL,
  archived_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- payment: early payment log, replaced by txn_payment. The only payment record in the dump.
CREATE TABLE cms_archive_payment (
  id int NOT NULL,
  item_number varchar(255) DEFAULT NULL,
  item_name varchar(255) DEFAULT NULL,
  payment_status varchar(255) DEFAULT NULL,
  payment_amount decimal(12,2) DEFAULT NULL,
  payment_currency varchar(255) DEFAULT NULL,
  txn_id varchar(255) DEFAULT NULL,
  create_at datetime DEFAULT NULL,
  archived_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- tb_whatsnew_home: a hand-picked homepage list, replaced by composer slots.
-- Not kept: added_ip, updated_ip.
CREATE TABLE cms_archive_whatsnew_home (
  id int NOT NULL,
  type int DEFAULT NULL COMMENT '1=Class,2=culture,3=Webinar,4=Product',
  table_id int DEFAULT NULL,
  table_name text,
  webinar_dispaly_upto datetime DEFAULT NULL,
  status int DEFAULT NULL COMMENT '0-inactive,1-active,2 -deleted',
  added_by int DEFAULT NULL,
  added_on datetime DEFAULT NULL,
  updated_by int DEFAULT NULL,
  updated_on datetime DEFAULT NULL,
  archived_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
