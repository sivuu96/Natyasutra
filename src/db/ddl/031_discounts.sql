-- 031_discounts.sql: product discounts, coupon and automatic, applied to courses and other cart items.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
-- Supersedes txn_coupon, txn_coupon_item and txn_coupon_account (007_commerce.sql). Those are kept
-- until their rows are migrated into these tables, then archived. See studio/docs/discounts.md.
--
-- One discount is one offer. It is either:
--   - automatic (no code: every eligible cart applies it), or
--   - coupon (one or more codes from txn_discount_code, each with its own usage limit).
-- Its effect is one of: a percentage off, an amount off, or a fixed price. Constraints are columns on the
-- discount. Filters on who and when are separate rows, because they are lists.
--
-- Money is stored in INR and USD, as elsewhere. Each discount has one currency rule per column: when USD is
-- NULL, the discount does not apply to USD orders. The application enforces that.

-- ---------- The offer ----------

CREATE TABLE txn_discount (
  id                       BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  name                     VARCHAR(160) NOT NULL,          -- internal name, for example "Monsoon 2027, 20 percent"
  public_label             VARCHAR(160) NULL,              -- what the customer sees: "Monsoon sale"
  description              VARCHAR(1000) NULL,
  kind                     ENUM('automatic','coupon') NOT NULL,
  status                   ENUM('draft','active','paused','archived') NOT NULL DEFAULT 'draft',

  -- Effect. Exactly one of the three, with the values it needs (CHECK below).
  effect_type              ENUM('percent_off','amount_off','fixed_price') NOT NULL,
  value_percent            DECIMAL(5,2) NULL,              -- percent_off: 0.01 to 100
  value_inr                DECIMAL(10,2) NULL,             -- amount_off or fixed_price, in rupees
  value_usd                DECIMAL(10,2) NULL,             -- the same in dollars; NULL means not offered in USD

  -- Applies to which price the item is sold at.
  applies_to_price_kind    ENUM('fresh','renewal','both') NOT NULL DEFAULT 'fresh',

  -- Validity window. valid_to NULL means open-ended.
  valid_from               DATETIME NOT NULL,
  valid_to                 DATETIME NULL,

  -- Constraints on the cart or the order. NULL means no limit.
  min_order_inr            DECIMAL(10,2) NULL,             -- the cart must total at least this, before discount
  min_order_usd            DECIMAL(10,2) NULL,
  min_quantity             SMALLINT UNSIGNED NULL,         -- total units across the cart
  min_distinct_items       SMALLINT UNSIGNED NULL,         -- different eligible items in the cart
  max_discount_inr         DECIMAL(10,2) NULL,             -- cap on what this discount may take off, in rupees
  max_discount_usd         DECIMAL(10,2) NULL,
  max_uses_total           INT UNSIGNED NULL,              -- across all customers, all codes
  max_uses_per_account     SMALLINT UNSIGNED NULL,         -- per customer
  max_per_order            TINYINT UNSIGNED NOT NULL DEFAULT 1,   -- how many times this discount may apply in one order

  -- Combining with other discounts.
  stacking                 ENUM('alone','with_others') NOT NULL DEFAULT 'alone',
  priority                 SMALLINT UNSIGNED NOT NULL DEFAULT 100,   -- lower applies first when several are eligible

  -- Scope of items. 'all_items' means every item except the excluded ones. 'listed_items' means only the linked ones.
  item_scope               ENUM('all_items','listed_items') NOT NULL DEFAULT 'listed_items',

  created_by               BIGINT UNSIGNED NULL,
  created_at               DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at               DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  archived_at              DATETIME NULL,
  legacy_coupon_id         BIGINT UNSIGNED NULL,           -- txn_coupon.id this was migrated from

  PRIMARY KEY (id),
  UNIQUE KEY uq_discount_legacy_coupon (legacy_coupon_id),
  KEY ix_discount_status_window (status, valid_from, valid_to),
  KEY ix_discount_kind (kind, status),
  CONSTRAINT fk_disc_created_by FOREIGN KEY (created_by) REFERENCES usr_accounts (id),
  CONSTRAINT ck_disc_window CHECK (valid_to IS NULL OR valid_to > valid_from),
  CONSTRAINT ck_disc_percent CHECK (effect_type <> 'percent_off' OR (value_percent > 0 AND value_percent <= 100)),
  CONSTRAINT ck_disc_value_inr CHECK (effect_type = 'percent_off' OR value_inr IS NOT NULL),
  CONSTRAINT ck_disc_percent_has_no_amount CHECK (effect_type <> 'percent_off' OR (value_inr IS NULL AND value_usd IS NULL)),
  CONSTRAINT ck_disc_usd_pair CHECK (value_usd IS NULL OR effect_type = 'percent_off' OR value_inr IS NOT NULL),
  CONSTRAINT ck_disc_min_uses CHECK (max_uses_per_account IS NULL OR max_uses_total IS NULL OR max_uses_per_account <= max_uses_total),
  CONSTRAINT ck_disc_max_per_order CHECK (max_per_order >= 1),
  CONSTRAINT ck_disc_cap_percent CHECK (effect_type <> 'percent_off' OR max_discount_usd IS NULL OR max_discount_inr IS NOT NULL)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Codes ----------

-- Each code is unique across the whole table, so a typed code finds exactly one offer.
-- code is stored in upper case; the application upper-cases input before lookup.
CREATE TABLE txn_discount_code (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  discount_id     BIGINT UNSIGNED NOT NULL,
  code            VARCHAR(40) NOT NULL,
  max_uses        INT UNSIGNED NULL,                    -- this code only; NULL means no limit
  times_used      INT UNSIGNED NOT NULL DEFAULT 0,      -- kept in step by the application, inside a transaction
  is_active       TINYINT(1) NOT NULL DEFAULT 1,
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  legacy_coupon_id BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_discount_code (code),
  KEY ix_discount_code_discount (discount_id),
  CONSTRAINT fk_disc_code_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT ck_disc_code_upper CHECK (code = UPPER(code)),
  CONSTRAINT ck_disc_code_uses CHECK (max_uses IS NULL OR times_used <= max_uses)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Which items ----------

-- Items the discount covers (mode include) or never covers (mode exclude). Many-to-many: one discount
-- covers many items, and one item is in many discounts. An item is a course, a collection of courses,
-- an album, a product, or any other cart item, because they are all cnt_item.
CREATE TABLE txn_discount_item (
  discount_id  BIGINT UNSIGNED NOT NULL,
  item_id      BIGINT UNSIGNED NOT NULL,
  mode         ENUM('include','exclude') NOT NULL DEFAULT 'include',
  PRIMARY KEY (discount_id, item_id),
  KEY ix_discount_item_item (item_id, mode),
  CONSTRAINT fk_disc_item_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT fk_disc_item_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Categories the discount covers, for example every Kathak class. A category holds many items and an item sits
-- in many categories, so this is a second many-to-many link beside txn_discount_item. Mode works the same way:
-- an excluded category removes its items, unless an item is listed as included on its own.
CREATE TABLE txn_discount_category (
  discount_id  BIGINT UNSIGNED NOT NULL,
  category_id  SMALLINT UNSIGNED NOT NULL,
  mode         ENUM('include','exclude') NOT NULL DEFAULT 'include',
  PRIMARY KEY (discount_id, category_id),
  KEY ix_discount_category_category (category_id, mode),
  CONSTRAINT fk_disc_category_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT fk_disc_category_category FOREIGN KEY (category_id) REFERENCES dim_category (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Who may use it ----------

-- Rules about the customer. A discount with no audience rule is open to everyone.
-- Several rules combine with AND. For example: returning_customer AND has_purchased item 442.
CREATE TABLE txn_discount_audience (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  discount_id  BIGINT UNSIGNED NOT NULL,
  rule         ENUM('new_customer','returning_customer','has_purchased_item','has_not_purchased_item',
                    'profile_interest','learning_state','country') NOT NULL,
  item_id      BIGINT UNSIGNED NULL,                   -- for the two purchase rules
  dimension_code VARCHAR(60) NULL,                     -- for profile_interest, learning_state, country
  value_code   VARCHAR(120) NULL,                      -- the value to match, for example mohiniyattam or IN
  PRIMARY KEY (id),
  KEY ix_disc_audience_discount (discount_id),
  CONSTRAINT fk_disc_audience_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT fk_disc_audience_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT ck_disc_audience_item CHECK (rule NOT IN ('has_purchased_item','has_not_purchased_item') OR item_id IS NOT NULL)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- A named list of customers. Used when the audience is chosen by hand, for example a batch of invited students.
CREATE TABLE txn_discount_account (
  discount_id  BIGINT UNSIGNED NOT NULL,
  account_id   BIGINT UNSIGNED NOT NULL,
  added_by     BIGINT UNSIGNED NULL,
  added_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (discount_id, account_id),
  KEY ix_disc_account_account (account_id),
  CONSTRAINT fk_disc_account_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT fk_disc_account_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_disc_account_added_by FOREIGN KEY (added_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- When ----------

-- Time windows within the validity period, for example a weekday evening offer. A discount with no window
-- rows applies at any time. Several rows make several windows. Times are in the store's time zone.
CREATE TABLE txn_discount_window (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  discount_id  BIGINT UNSIGNED NOT NULL,
  weekdays     TINYINT UNSIGNED NOT NULL DEFAULT 127,    -- bitmask: Monday 1, Tuesday 2 ... Sunday 64; 127 = all days
  start_time   TIME NOT NULL DEFAULT '00:00:00',
  end_time     TIME NOT NULL DEFAULT '23:59:59',
  timezone     VARCHAR(40) NOT NULL DEFAULT 'Asia/Kolkata',
  PRIMARY KEY (id),
  KEY ix_disc_window_discount (discount_id),
  CONSTRAINT fk_disc_window_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT ck_disc_window_days CHECK (weekdays BETWEEN 1 AND 127),
  CONSTRAINT ck_disc_window_times CHECK (end_time > start_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- What was actually used ----------

-- One row each time a discount is applied to a real order. This is the record that counts usage limits.
-- It is written when the order is paid, not when the cart shows the price, so abandoned carts don't use up a limit.
CREATE TABLE txn_discount_redemption (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  discount_id  BIGINT UNSIGNED NOT NULL,
  code_id      BIGINT UNSIGNED NULL,                  -- NULL for automatic discounts
  order_id     BIGINT UNSIGNED NOT NULL,
  account_id   BIGINT UNSIGNED NOT NULL,
  amount_inr   DECIMAL(10,2) NOT NULL,
  amount_usd   DECIMAL(10,2) NULL,
  status       ENUM('applied','reversed') NOT NULL DEFAULT 'applied',  -- reversed when the order is refunded or cancelled
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_redemption_discount (discount_id, status),
  KEY ix_redemption_account (account_id, discount_id, status),
  KEY ix_redemption_order (order_id),
  CONSTRAINT fk_redemption_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT fk_redemption_code FOREIGN KEY (code_id) REFERENCES txn_discount_code (id),
  CONSTRAINT fk_redemption_order FOREIGN KEY (order_id) REFERENCES txn_order (id),
  CONSTRAINT fk_redemption_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT ck_redemption_amount CHECK (amount_inr >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Which discounts an order used, with the total they took off. A discount can apply more than once
-- (max_per_order), so one order can have several rows for the same discount, each with its own redemption.
CREATE TABLE txn_order_discount (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id     BIGINT UNSIGNED NOT NULL,
  discount_id  BIGINT UNSIGNED NOT NULL,
  redemption_id BIGINT UNSIGNED NULL,
  amount_inr   DECIMAL(10,2) NOT NULL,
  amount_usd   DECIMAL(10,2) NULL,
  PRIMARY KEY (id),
  KEY ix_order_discount_order (order_id),
  KEY ix_order_discount_discount (discount_id),
  CONSTRAINT fk_order_discount_order FOREIGN KEY (order_id) REFERENCES txn_order (id),
  CONSTRAINT fk_order_discount_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT fk_order_discount_redemption FOREIGN KEY (redemption_id) REFERENCES txn_discount_redemption (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- The discount on each order line. This is what refunds and the revenue split use: a refund returns the
-- discount share of that line, and a payout is calculated on the amount after discount.
CREATE TABLE txn_order_item_discount (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_item_id    BIGINT UNSIGNED NOT NULL,
  order_discount_id BIGINT UNSIGNED NOT NULL,
  amount_inr       DECIMAL(10,2) NOT NULL,
  amount_usd       DECIMAL(10,2) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_order_item_discount (order_item_id, order_discount_id),
  KEY ix_order_item_discount_od (order_discount_id),
  CONSTRAINT fk_oid_order_item FOREIGN KEY (order_item_id) REFERENCES txn_order_item (id),
  CONSTRAINT fk_oid_order_discount FOREIGN KEY (order_discount_id) REFERENCES txn_order_discount (id),
  CONSTRAINT ck_oid_amount CHECK (amount_inr >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
