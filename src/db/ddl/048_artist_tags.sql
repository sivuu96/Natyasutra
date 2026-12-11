-- An artist's tags, typed in the Tags box of their page's "Search engines and sharing", for the site's own
-- search, as classes, art forms and programmes have (review, 2026-12-12).

CREATE TABLE usr_contributor_tag (
  contributor_id bigint unsigned NOT NULL,
  tag_id int unsigned NOT NULL,
  PRIMARY KEY (contributor_id,tag_id),
  KEY ix_contributor_tag_tag (tag_id),
  CONSTRAINT fk_contributor_tag_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_contributor_tag_tag FOREIGN KEY (tag_id) REFERENCES cnt_tag (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
