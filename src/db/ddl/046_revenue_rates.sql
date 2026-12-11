-- Revenue share in layers (2026-12-11). Structure only: db/revenue_layers.py moves the old site's rules
-- onto it, once, on the day the business switches.
--
-- How a sale is split from then on, most specific first, as it stood on the day of the sale:
--   1. a class exception (rev_split_rule kind 'exception'): only what differs for that class, such as
--      marketing or who is paid what share;
--   2. the guru's own share (rev_rate with a contributor_id);
--   3. the site rates (rev_rate with no contributor): gateway, GST, marketing, TDS and the standard
--      guru share. The platform's share is what is left.
-- Changes start on a date, today or later: past sales keep what they were worked out with. Each
-- revenue line keeps the percentage it used (rev_revenue_line.percent), so history never moves.

-- rev_rate  One percentage for a head, from a date until the next row for the same head (and person).
--           contributor_id NULL: a site rate. contributor_id set: that person's own share; a row there
--           with percent NULL means "back to the site's standard share" from that date.
CREATE TABLE rev_rate (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  head_id         SMALLINT UNSIGNED NOT NULL,
  contributor_id  BIGINT UNSIGNED NULL,
  percent         DECIMAL(6,3) NULL,
  valid_from      DATE NOT NULL,
  note            VARCHAR(255) NULL,
  created_by      BIGINT UNSIGNED NULL,
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_rate_head (head_id, contributor_id, valid_from),
  KEY ix_rate_contributor (contributor_id),
  CONSTRAINT fk_rate_head FOREIGN KEY (head_id) REFERENCES rev_deduction_head (id),
  CONSTRAINT fk_rate_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id),
  CONSTRAINT fk_rate_created_by FOREIGN KEY (created_by) REFERENCES usr_accounts (id),
  CONSTRAINT ck_rate_percent CHECK (percent IS NULL OR (percent >= 0 AND percent <= 100)),
  CONSTRAINT ck_rate_site_has_percent CHECK (percent IS NOT NULL OR contributor_id IS NOT NULL)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- rev_split_rule.kind  'full': a rule with every line, as the old site kept them (history; it still splits
--                      sales in its dates). 'exception': a class's own marketing or shares; the rest
--                      comes from the rates.
ALTER TABLE rev_split_rule
  ADD COLUMN kind ENUM('full','exception') NOT NULL DEFAULT 'full' AFTER price_id;

-- What each line of a worked-out sale used: its percentage, and the rate it came from (NULL for a rule
-- line, or for the platform's share, which is what is left).
ALTER TABLE rev_revenue_line
  ADD COLUMN percent DECIMAL(6,3) NULL AFTER amount,
  ADD COLUMN rate_id BIGINT UNSIGNED NULL AFTER rule_line_id,
  ADD KEY ix_revenue_line_rate (rate_id),
  ADD CONSTRAINT fk_revline_rate FOREIGN KEY (rate_id) REFERENCES rev_rate (id);

-- The permission's wording, for what it now covers.
UPDATE usr_permissions SET description = 'Change deduction heads, revenue rates, shares and class exceptions'
  WHERE code = 'revenue.manage';
