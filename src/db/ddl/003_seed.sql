-- 003_seed.sql: fixed reference values from the decision log.
-- Safe to re-run: INSERT IGNORE skips rows that already exist.

INSERT IGNORE INTO dim_contributor_role (code, label, sort_order) VALUES
  ('primary', 'Primary guru', 1),
  ('co_teacher', 'Co-teacher', 2),
  ('artist', 'Artist', 3),
  ('producer', 'Producer', 4),
  ('credit', 'Credit', 5);

INSERT IGNORE INTO dim_article_type (code, label, sort_order) VALUES
  ('latest_update', 'Latest Updates', 1),
  ('media', 'Media', 2);

INSERT IGNORE INTO dim_track_type (code, label, sort_order, legacy_table, legacy_id) VALUES
  ('explanation', 'Explanation', 1, 'tb_video_track_type', 1),
  ('teach', 'Teach', 2, 'tb_video_track_type', 2),
  ('performance', 'Performance', 3, 'tb_video_track_type', 3),
  ('poem_in_action', 'Poem in action', 4, 'tb_video_track_type', 4);

INSERT IGNORE INTO dim_section_type (code, label, sort_order) VALUES
  ('what_you_learn', 'What you will learn', 1),
  ('requirements', 'Requirements', 2),
  ('includes', 'What is included', 3),
  ('description', 'Description', 4),
  ('extra', 'More information', 5);

INSERT IGNORE INTO dim_attribute_key (code, value_type, is_filterable, description) VALUES
  ('is_art_form', 'boolean', 1, 'The programme is an art form'),
  ('album_type', 'string', 1, 'Legacy album type code'),
  ('individual_purchase', 'boolean', 1, 'Album can be bought on its own'),
  ('subscription_eligible', 'boolean', 1, 'Album is included in a subscription'),
  ('event_id', 'number', 0, 'Legacy gallery event id'),
  ('gallery_from', 'date', 0, 'Gallery start date'),
  ('gallery_to', 'date', 0, 'Gallery end date');
