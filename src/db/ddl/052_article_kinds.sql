-- Articles as two kinds with their own fields (review, 2026-12-13).
-- Media coverage: the newspaper or channel is picked from a list (dim_publication), and the clipping
-- (a PDF) is kept with it. Any article can be linked to any number of artists, art forms and classes
-- (cnt_article_link), in place of the one related class.

CREATE TABLE dim_publication (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  name varchar(160) NOT NULL,
  is_active tinyint(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (id),
  UNIQUE KEY uq_publication_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

INSERT INTO dim_publication (name)
SELECT DISTINCT TRIM(source_name) FROM cnt_article WHERE source_name IS NOT NULL AND TRIM(source_name) <> '';

ALTER TABLE cnt_article
  ADD COLUMN publication_id smallint unsigned DEFAULT NULL AFTER article_type_id,
  ADD COLUMN clipping_key varchar(500) DEFAULT NULL AFTER source_url,
  ADD KEY fk_article_publication (publication_id),
  ADD CONSTRAINT fk_article_publication FOREIGN KEY (publication_id) REFERENCES dim_publication (id);

UPDATE cnt_article a JOIN dim_publication p ON p.name = TRIM(a.source_name) SET a.publication_id = p.id;

CREATE TABLE cnt_article_link (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  article_item_id bigint unsigned NOT NULL,
  contributor_id bigint unsigned DEFAULT NULL,
  category_id smallint unsigned DEFAULT NULL,
  class_item_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  KEY ix_article_link_article (article_item_id),
  KEY ix_article_link_contributor (contributor_id),
  KEY ix_article_link_category (category_id),
  KEY ix_article_link_class (class_item_id),
  CONSTRAINT fk_article_link_article FOREIGN KEY (article_item_id) REFERENCES cnt_article (item_id),
  CONSTRAINT fk_article_link_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_article_link_category FOREIGN KEY (category_id) REFERENCES dim_category (id),
  CONSTRAINT fk_article_link_class FOREIGN KEY (class_item_id) REFERENCES cnt_item (id),
  CONSTRAINT ck_article_link_one CHECK ((contributor_id IS NOT NULL) + (category_id IS NOT NULL)
                                        + (class_item_id IS NOT NULL) = 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

INSERT INTO cnt_article_link (article_item_id, class_item_id)
SELECT item_id, related_item_id FROM cnt_article WHERE related_item_id IS NOT NULL;

ALTER TABLE cnt_article
  DROP FOREIGN KEY fk_article_related,
  DROP INDEX ix_article_related,
  DROP COLUMN related_item_id,
  DROP COLUMN source_name;
