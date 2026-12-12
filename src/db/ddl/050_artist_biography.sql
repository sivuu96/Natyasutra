-- Twelfth review (2026-12-12): an artist's biography is one text with headings in it, as a class's
-- description is (seventh review). Their biography sections are added to it in order: each heading as a
-- heading, then its text. Sections hidden from the site are left out.
--
-- 31 sections had a picture beside them. A rich-text box holds no pictures, so they become the artist's
-- pictures, in the same order, with the section's heading as their description.
--
-- usr_contributor_descriptions is no longer used. Its rows are kept as they were; it goes with the next
-- squash of these files.

ALTER TABLE usr_contributor_profiles ADD COLUMN biography mediumtext NULL AFTER short_bio;

CREATE TABLE usr_contributor_picture (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  contributor_id bigint unsigned NOT NULL,
  image_key varchar(500) NOT NULL,
  alt_text varchar(255) DEFAULT NULL,
  display_order smallint unsigned NOT NULL DEFAULT 0,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_contributor_picture_person (contributor_id, display_order),
  CONSTRAINT fk_contributor_picture_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Long enough for every artist's sections together.
SET SESSION group_concat_max_len = 4194304;

-- An artist with shown sections but no profile row gets one to hold the text.
INSERT INTO usr_contributor_profiles (contributor_id)
SELECT DISTINCT d.contributor_id
FROM usr_contributor_descriptions d
WHERE d.is_active = 1
  AND NOT EXISTS (SELECT 1 FROM usr_contributor_profiles p WHERE p.contributor_id = d.contributor_id);

UPDATE usr_contributor_profiles p
JOIN (
  SELECT d.contributor_id,
         GROUP_CONCAT(
           CONCAT(
             IF(TRIM(IFNULL(d.title, '')) = '', '',
                CONCAT('<h2>',
                       REPLACE(REPLACE(REPLACE(TRIM(d.title), '&', '&amp;'), '<', '&lt;'), '>', '&gt;'),
                       '</h2>')),
             IFNULL(d.html_text, ''))
           ORDER BY d.id SEPARATOR '') AS bio
  FROM usr_contributor_descriptions d
  WHERE d.is_active = 1
  GROUP BY d.contributor_id
) m ON m.contributor_id = p.contributor_id
SET p.biography = m.bio;

INSERT INTO usr_contributor_picture (contributor_id, image_key, alt_text, display_order)
SELECT d.contributor_id, TRIM(d.image_key), LEFT(NULLIF(TRIM(IFNULL(d.title, '')), ''), 255),
       ROW_NUMBER() OVER (PARTITION BY d.contributor_id ORDER BY d.id)
FROM usr_contributor_descriptions d
WHERE d.is_active = 1 AND TRIM(IFNULL(d.image_key, '')) <> '';
