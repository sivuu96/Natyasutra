-- Eighth review (2026-12-10).
-- cnt_art_form_quote  An art form page's quotes: one per artist of that art form, with the picture shown
--                     beside it. On the site, the quote and the picture change together, one artist after
--                     another, in display_order. Set on the art form's Artists tab. picture_key is a
--                     stored picture or a link; empty means the artist's profile photo. Only artists whose
--                     main art form it is (usr_contributor_area) are shown; a row stays if that changes.
CREATE TABLE cnt_art_form_quote (
  category_id     SMALLINT UNSIGNED NOT NULL,
  contributor_id  BIGINT UNSIGNED NOT NULL,
  quote_text      VARCHAR(1000) NOT NULL,
  picture_key     VARCHAR(500) NULL,
  display_order   SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  updated_by      BIGINT UNSIGNED NULL,
  PRIMARY KEY (category_id, contributor_id),
  KEY ix_art_form_quote_contributor (contributor_id),
  CONSTRAINT fk_art_form_quote_category FOREIGN KEY (category_id) REFERENCES dim_category (id),
  CONSTRAINT fk_art_form_quote_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_art_form_quote_updated_by FOREIGN KEY (updated_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
