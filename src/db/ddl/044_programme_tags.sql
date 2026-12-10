-- Ninth review (2026-12-11): programmes get tags, as classes and art forms have, for the site's own search
-- (never sent to search engines), and the old site's share pictures. db/catalogue_review.py (steps 11 and
-- 14) does the same from the old database on a fresh load; this file brings them to a database whose
-- old-site copy is gone (dev). Made from that load: only keyword text, file names and old programme ids.
-- Only programmes with no tags or share picture yet get them, so the team's own are never undone. The share
-- pictures are old files (legacy/level/...): db/copy_legacy_files.py copies them into storage.

CREATE TABLE dim_level_tag (
  level_id SMALLINT UNSIGNED NOT NULL,
  tag_id INT UNSIGNED NOT NULL,
  PRIMARY KEY (level_id, tag_id),
  KEY ix_level_tag_tag (tag_id),
  CONSTRAINT fk_level_tag_level FOREIGN KEY (level_id) REFERENCES dim_level (id),
  CONSTRAINT fk_level_tag_tag FOREIGN KEY (tag_id) REFERENCES cnt_tag (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

INSERT IGNORE INTO cnt_tag (slug, label) VALUES
  ('beginners-dance-lessons', 'beginners dance lessons'),
  ('classical-dance-instructions', 'Classical dance instructions'),
  ('beginners-program-for-kathak', 'Beginners program for Kathak'),
  ('kathak-for-inexperienced', 'Kathak for inexperienced'),
  ('dance-basics-for-beginners', 'dance basics for beginners'),
  ('beginners-programmes', 'beginners programmes'),
  ('beginners-certificate', 'beginners certificate'),
  ('dance-lesson-for-beginners', 'dance lesson for beginners'),
  ('dance-videos', 'dance videos'),
  ('dance-basics', 'dance basics'),
  ('basic-hand-movements', 'basic hand movements'),
  ('dance-learning-programme', 'dance Learning Programme'),
  ('intermediate-dance-lessons', 'Intermediate dance lessons'),
  ('intermediate-steps', 'intermediate steps'),
  ('dance-class-at-home', 'dance class at home'),
  ('dance-course', 'dance course'),
  ('choreography-dance-class', 'choreography dance class'),
  ('online-dance-classes', 'online dance classes'),
  ('online-dance-classes-free', 'online dance classes free'),
  ('online-dance-class-ideas', 'online dance class ideas'),
  ('online-dance-course-with-certificate', 'online dance course with certificate'),
  ('online-dance-classes-youtube', 'online dance classes youtube'),
  ('online-dance-classes-india', 'online dance classes india'),
  ('learn-dance-routines-online', 'learn dance routines online'),
  ('classical-dance-performances', 'Classical Dance Performances'),
  ('natya-sutra-online-performance-videos', 'Natya sutra online performance videos'),
  ('bharatanatyam-performance', 'Bharatanatyam performance'),
  ('classical-dance', 'classical dance'),
  ('bharatanayam-dance-steps', 'bharatanayam dance steps'),
  ('rajashree-warrier-performance-videos', 'Rajashree Warrier performance videos'),
  ('krishna-devotional-compositions', 'Krishna devotional compositions'),
  ('nrithya-bharatanatyam-compositions', 'nrithya Bharatanatyam compositions'),
  ('storytelling', 'Storytelling'),
  ('storytelling-through-dance-for-kids', 'storytelling through dance for kids'),
  ('storytelling-video', 'storytelling video'),
  ('story-telling-for-kids', 'story telling for kids'),
  ('story-through-dance-form', 'story through dance form'),
  ('panchatantra-stories', 'panchatantra stories'),
  ('indian-mythological-stories', 'Indian Mythological Stories'),
  ('indian-short-stories', 'Indian Short Stories'),
  ('famous-indian-folk-tales', 'famous indian folk tales'),
  ('folk-tales-story-with-moral-lesson', 'folk tales story with moral lesson'),
  ('inspirational-moral-stories', 'inspirational moral stories'),
  ('short-stories-with-moral-values', 'short stories with moral values'),
  ('good-moral-stories', 'good moral stories'),
  ('dance-master-classes-online', 'dance master classes online'),
  ('masterclass-dance', 'masterclass dance'),
  ('masterclass-dance-class', 'masterclass dance class'),
  ('dance-master-classes-near-me', 'dance master classes near me'),
  ('dance-masters', 'dance masters'),
  ('gita-govindam', 'Gita Govindam'),
  ('gita-govinda', 'Gita Govinda'),
  ('jayadeva', 'Jayadeva'),
  ('radha-krishna', 'Radha Krishna'),
  ('ashtapadi', 'Ashtapadi'),
  ('indian-classical-dance', 'Indian Classical Dance'),
  ('kathak', 'Kathak'),
  ('bharatanatyam', 'Bharatanatyam'),
  ('mohiniyattam', 'Mohiniyattam'),
  ('odissi', 'Odissi'),
  ('gita-govindam-classes', 'Gita Govindam Classes'),
  ('learn-gita-govindam-online', 'Learn Gita Govindam Online'),
  ('jayadeva-poetry', 'Jayadeva Poetry'),
  ('bhakti-literature', 'Bhakti Literature'),
  ('indian-culture', 'Indian Culture'),
  ('sanskrit-literature', 'Sanskrit Literature'),
  ('natyasutra-online', 'Natyasutra Online'),
  ('techniques-in-classical-dance', 'Techniques in Classical Dance'),
  ('dance-techniques', 'dance techniques'),
  ('why-is-technique-important-in-dance', 'why is technique important in dance'),
  ('dance-skills-and-techniques', 'dance skills and techniques'),
  ('performance-techniques-dance', 'performance techniques dance'),
  ('dance-techniques-for-beginners', 'dance techniques for beginners'),
  ('lengthening-techniques-in-dancing', 'lengthening techniques in dancing'),
  ('modern-techniques-dance', 'modern techniques dance'),
  ('natyasutra', 'natyasutra'),
  ('natyasutraonline', 'natyasutraonline'),
  ('padam-dance-classes-online', 'padam dance classes online'),
  ('learn-padam-online', 'learn padam online'),
  ('padam-in-bharatanatyam', 'padam in bharatanatyam'),
  ('bharatanatyam-padam', 'bharatanatyam padam'),
  ('classical-dance-padam', 'classical dance padam'),
  ('padam-dance-lessons', 'padam dance lessons'),
  ('online-bharatanatyam-classes', 'online bharatanatyam classes'),
  ('abhinaya-padam', 'abhinaya padam'),
  ('indian-classical-dance-lessons', 'Indian classical dance lessons'),
  ('padam-tutorials', 'padam tutorials');

INSERT INTO dim_level_tag (level_id, tag_id)
  SELECT DISTINCT l.id, t.id FROM dim_level l JOIN cnt_tag t ON t.slug IN ('beginners-dance-lessons', 'classical-dance-instructions', 'beginners-program-for-kathak', 'kathak-for-inexperienced', 'dance-basics-for-beginners', 'beginners-programmes', 'beginners-certificate', 'dance-lesson-for-beginners', 'dance-videos', 'dance-basics', 'basic-hand-movements', 'dance-learning-programme')
  WHERE l.legacy_table = 'tb_level' AND l.legacy_id = 1
    AND NOT EXISTS (SELECT 1 FROM (SELECT level_id FROM dim_level_tag) d WHERE d.level_id = l.id);

INSERT INTO dim_level_tag (level_id, tag_id)
  SELECT DISTINCT l.id, t.id FROM dim_level l JOIN cnt_tag t ON t.slug IN ('intermediate-dance-lessons', 'classical-dance-instructions', 'intermediate-steps', 'dance-class-at-home', 'dance-course', 'choreography-dance-class', 'online-dance-classes')
  WHERE l.legacy_table = 'tb_level' AND l.legacy_id = 2
    AND NOT EXISTS (SELECT 1 FROM (SELECT level_id FROM dim_level_tag) d WHERE d.level_id = l.id);

INSERT INTO dim_level_tag (level_id, tag_id)
  SELECT DISTINCT l.id, t.id FROM dim_level l JOIN cnt_tag t ON t.slug IN ('online-dance-classes-free', 'online-dance-class-ideas', 'online-dance-course-with-certificate', 'online-dance-classes-youtube', 'online-dance-classes-india', 'learn-dance-routines-online')
  WHERE l.legacy_table = 'tb_level' AND l.legacy_id = 3
    AND NOT EXISTS (SELECT 1 FROM (SELECT level_id FROM dim_level_tag) d WHERE d.level_id = l.id);

INSERT INTO dim_level_tag (level_id, tag_id)
  SELECT DISTINCT l.id, t.id FROM dim_level l JOIN cnt_tag t ON t.slug IN ('classical-dance-performances', 'natya-sutra-online-performance-videos', 'bharatanatyam-performance', 'classical-dance', 'bharatanayam-dance-steps', 'rajashree-warrier-performance-videos', 'krishna-devotional-compositions', 'nrithya-bharatanatyam-compositions')
  WHERE l.legacy_table = 'tb_level' AND l.legacy_id = 4
    AND NOT EXISTS (SELECT 1 FROM (SELECT level_id FROM dim_level_tag) d WHERE d.level_id = l.id);

INSERT INTO dim_level_tag (level_id, tag_id)
  SELECT DISTINCT l.id, t.id FROM dim_level l JOIN cnt_tag t ON t.slug IN ('storytelling', 'storytelling-through-dance-for-kids', 'storytelling-video', 'story-telling-for-kids', 'story-through-dance-form', 'panchatantra-stories', 'indian-mythological-stories', 'indian-short-stories', 'famous-indian-folk-tales', 'folk-tales-story-with-moral-lesson', 'inspirational-moral-stories', 'short-stories-with-moral-values', 'good-moral-stories')
  WHERE l.legacy_table = 'tb_level' AND l.legacy_id = 5
    AND NOT EXISTS (SELECT 1 FROM (SELECT level_id FROM dim_level_tag) d WHERE d.level_id = l.id);

INSERT INTO dim_level_tag (level_id, tag_id)
  SELECT DISTINCT l.id, t.id FROM dim_level l JOIN cnt_tag t ON t.slug IN ('dance-master-classes-online', 'masterclass-dance', 'online-dance-classes', 'masterclass-dance-class', 'dance-master-classes-near-me', 'dance-masters')
  WHERE l.legacy_table = 'tb_level' AND l.legacy_id = 6
    AND NOT EXISTS (SELECT 1 FROM (SELECT level_id FROM dim_level_tag) d WHERE d.level_id = l.id);

INSERT INTO dim_level_tag (level_id, tag_id)
  SELECT DISTINCT l.id, t.id FROM dim_level l JOIN cnt_tag t ON t.slug IN ('gita-govindam', 'gita-govinda', 'jayadeva', 'radha-krishna', 'ashtapadi', 'classical-dance', 'indian-classical-dance', 'kathak', 'bharatanatyam', 'mohiniyattam', 'odissi', 'gita-govindam-classes', 'learn-gita-govindam-online', 'jayadeva-poetry', 'bhakti-literature', 'indian-culture', 'sanskrit-literature', 'natyasutra-online')
  WHERE l.legacy_table = 'tb_level' AND l.legacy_id = 7
    AND NOT EXISTS (SELECT 1 FROM (SELECT level_id FROM dim_level_tag) d WHERE d.level_id = l.id);

INSERT INTO dim_level_tag (level_id, tag_id)
  SELECT DISTINCT l.id, t.id FROM dim_level l JOIN cnt_tag t ON t.slug IN ('techniques-in-classical-dance', 'dance-techniques', 'why-is-technique-important-in-dance', 'dance-skills-and-techniques', 'performance-techniques-dance', 'dance-techniques-for-beginners', 'lengthening-techniques-in-dancing', 'modern-techniques-dance', 'online-dance-classes', 'online-dance-class-ideas', 'online-dance-course-with-certificate', 'learn-dance-routines-online', 'natyasutra', 'natyasutraonline')
  WHERE l.legacy_table = 'tb_level' AND l.legacy_id = 9
    AND NOT EXISTS (SELECT 1 FROM (SELECT level_id FROM dim_level_tag) d WHERE d.level_id = l.id);

INSERT INTO dim_level_tag (level_id, tag_id)
  SELECT DISTINCT l.id, t.id FROM dim_level l JOIN cnt_tag t ON t.slug IN ('padam-dance-classes-online', 'learn-padam-online', 'padam-in-bharatanatyam', 'bharatanatyam-padam', 'classical-dance-padam', 'padam-dance-lessons', 'online-bharatanatyam-classes', 'abhinaya-padam', 'indian-classical-dance-lessons', 'padam-tutorials')
  WHERE l.legacy_table = 'tb_level' AND l.legacy_id = 11
    AND NOT EXISTS (SELECT 1 FROM (SELECT level_id FROM dim_level_tag) d WHERE d.level_id = l.id);

UPDATE dim_level SET share_image_key = 'legacy/level/beginners.jpg' WHERE legacy_table = 'tb_level' AND legacy_id = 1 AND share_image_key IS NULL;

UPDATE dim_level SET share_image_key = 'legacy/level/intermediate.jpg' WHERE legacy_table = 'tb_level' AND legacy_id = 2 AND share_image_key IS NULL;

UPDATE dim_level SET share_image_key = 'legacy/level/compositions.jpg' WHERE legacy_table = 'tb_level' AND legacy_id = 3 AND share_image_key IS NULL;

UPDATE dim_level SET share_image_key = 'legacy/level/performance.jpg' WHERE legacy_table = 'tb_level' AND legacy_id = 4 AND share_image_key IS NULL;

UPDATE dim_level SET share_image_key = 'legacy/level/master-class.jpg' WHERE legacy_table = 'tb_level' AND legacy_id = 6 AND share_image_key IS NULL;

UPDATE dim_level SET share_image_key = 'legacy/level/gita-govindam.jpg' WHERE legacy_table = 'tb_level' AND legacy_id = 7 AND share_image_key IS NULL;

UPDATE dim_level SET share_image_key = 'legacy/level/technique.jpg' WHERE legacy_table = 'tb_level' AND legacy_id = 9 AND share_image_key IS NULL;

UPDATE dim_level SET share_image_key = 'legacy/level/padam-javeli.jpg' WHERE legacy_table = 'tb_level' AND legacy_id = 11 AND share_image_key IS NULL;
