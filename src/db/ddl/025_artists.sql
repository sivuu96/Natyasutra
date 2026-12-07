-- 025_artists.sql: the business's fifth round of review (2026-12-07).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- Everyone is an artist. "Guru" is only the word the live site uses for dance artists, so the admin's
-- "Gurus and artists" becomes "Artists", split by kind, one kind per section of the catalogue: Dance
-- artists, Music artists, Beyond Dance artists, and any section added later. A person can be more than
-- one kind (Rajashree Warrier dances and sings).
--
-- usr_contributor_area  One row per kind an artist is: the section (dim_class_area), the artist's main
--                       category in that section's list (a dance form, a music category, a Beyond Dance
--                       topic), and, for dance artists only, their level: Veteran Guru, Contemporary
--                       Guru or Art Practitioner. Filled by db/catalogue_review.py from the old site.
-- usr_contributors      merged_into_id: the old site kept some people twice (as a guru and as a music
--                       artist). The two records become one; the one merged away points to the one kept,
--                       so its old page address still leads to the right person.
--                       contributor_type stays for the loader; the admin shows kinds instead, and
--                       'producer' (a company such as Invis Multimedia) stays its own kind.
-- dim_class_area        item_noun / item_noun_plural: what a section calls the things in it. Dance has
--                       classes; Beyond Dance has series. Music's list of categories is "Music category".

CREATE TABLE usr_contributor_area (
  contributor_id     BIGINT UNSIGNED NOT NULL,
  area_id            SMALLINT UNSIGNED NOT NULL,
  main_category_id   SMALLINT UNSIGNED NULL,
  guru_level         ENUM('veteran','contemporary','practitioner') NULL,
  PRIMARY KEY (contributor_id, area_id),
  KEY ix_contrib_area_area (area_id),
  KEY ix_contrib_area_category (main_category_id),
  CONSTRAINT fk_contrib_area_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_contrib_area_area FOREIGN KEY (area_id) REFERENCES dim_class_area (id),
  CONSTRAINT fk_contrib_area_category FOREIGN KEY (main_category_id) REFERENCES dim_category (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

ALTER TABLE usr_contributors
  ADD COLUMN merged_into_id BIGINT UNSIGNED NULL AFTER published_from,
  ADD CONSTRAINT fk_contributors_merged FOREIGN KEY (merged_into_id) REFERENCES usr_contributors (id);

ALTER TABLE dim_class_area
  ADD COLUMN item_noun VARCHAR(40) NOT NULL DEFAULT 'class' AFTER category_label,
  ADD COLUMN item_noun_plural VARCHAR(40) NOT NULL DEFAULT 'classes' AFTER item_noun;

UPDATE dim_class_area SET item_noun = 'series', item_noun_plural = 'series' WHERE code = 'culture';
UPDATE dim_class_area SET category_label = 'Music category' WHERE code = 'music';
