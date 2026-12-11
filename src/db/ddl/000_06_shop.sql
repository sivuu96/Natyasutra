-- Shop. Carts, orders, payments, refunds, access (entitlements), discounts and shipments.
-- Part of the baseline schema written by db/tools/make_baseline.py on 2026-12-11. A note marked (NNN_name.sql) is from that older file, in git under the tag
-- before-squash.

-- Where a customer wants products sent. Chosen at checkout, kept for reuse.
CREATE TABLE txn_delivery_address (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  account_id bigint unsigned NOT NULL,
  recipient_name varchar(255) NOT NULL,
  phone_country_code varchar(8) DEFAULT NULL,
  phone varchar(20) DEFAULT NULL,
  alternate_phone varchar(20) DEFAULT NULL,
  address_line varchar(500) NOT NULL,
  landmark varchar(255) DEFAULT NULL,
  city varchar(120) DEFAULT NULL,
  country_id smallint unsigned DEFAULT NULL,
  state_id smallint unsigned DEFAULT NULL,
  state_text varchar(120) DEFAULT NULL,
  pincode varchar(12) DEFAULT NULL,
  is_active tinyint(1) NOT NULL DEFAULT '1',
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_delivery_address_legacy (legacy_id),
  KEY ix_delivery_address_account (account_id,is_active),
  KEY fk_deladdr_country (country_id),
  KEY fk_deladdr_state (state_id),
  CONSTRAINT fk_deladdr_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_deladdr_country FOREIGN KEY (country_id) REFERENCES dim_countries (id),
  CONSTRAINT fk_deladdr_state FOREIGN KEY (state_id) REFERENCES dim_states (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- One order per checkout. Amounts are stored in both currencies, as the legacy table did.
-- (007_commerce.sql) Foreign keys from txn_order to tables created later in this file.
-- (026_legacy_business.sql) 026_legacy_business.sql: the old site's business history (2026-12-08).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- The full export of the old site (8 December 2026) has the customers, orders, payments, revenue and
-- payouts the first dump lacked. db/migrate_legacy_sales.py loads them. Decided by the business:
--
-- txn_order        A checkout that was never paid is an abandoned checkout, as on most shops: kept
--                  for history, closed, and off the main Orders list ('abandoned'). The old site's
--                  gateway leftovers (status 2) and its status 5 load as abandoned; failures as
--                  'failed'. New unpaid checkouts close after a time limit (cfg_setting).
-- usr_contributors shares_from: the day from which a person's share of sales counts as earned. The
--                  old site's tb_guru_basics.revenue_from (Guru Dr Pali Chandra: 1 April 2022).
--                  Shares before it are kept as history, and are not owed.
-- rev_payout       Gurus are paid once a year, for a financial year (April to March): period_from
--                  and period_to say which sales a payment covers. The old site's payouts (2020 to
--                  2023) have no period. 'workshop_fee' is a fee for a workshop, paid apart from the
--                  share of online sales (the old site's payouts marked Workshop), like a project fee.
-- cfg_setting      Settings that are one value for the whole site. The first: how many hours an
--                  unpaid checkout stays open before it counts as abandoned.
-- Columns:
--   order_number: human-readable, shown to the customer
--   tax_inr: sum of the order lines' tax
--   total_inr: what the customer pays: subtotal - discount + tax
--   legacy_status_code: legacy transaction_status as it was
CREATE TABLE txn_order (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  account_id bigint unsigned NOT NULL,
  order_number varchar(40) NOT NULL,
  status enum('initiated','at_gateway','paid','failed','refunded','cancelled','abandoned') NOT NULL DEFAULT 'initiated',
  currency char(3) NOT NULL DEFAULT 'INR',
  subtotal_inr decimal(10,2) NOT NULL DEFAULT '0.00',
  subtotal_usd decimal(10,2) DEFAULT NULL,
  discount_inr decimal(10,2) NOT NULL DEFAULT '0.00',
  discount_usd decimal(10,2) DEFAULT NULL,
  tax_inr decimal(10,2) NOT NULL DEFAULT '0.00',
  tax_usd decimal(10,2) DEFAULT NULL,
  total_inr decimal(10,2) NOT NULL DEFAULT '0.00',
  total_usd decimal(10,2) DEFAULT NULL,
  refunded_inr decimal(10,2) NOT NULL DEFAULT '0.00',
  refunded_usd decimal(10,2) DEFAULT NULL,
  delivery_address_id bigint unsigned DEFAULT NULL,
  legacy_status_code tinyint unsigned DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_order_number (order_number),
  UNIQUE KEY uq_order_legacy (legacy_id),
  KEY ix_order_account (account_id,created_at),
  KEY ix_order_status (status,created_at),
  KEY fk_order_address (delivery_address_id),
  KEY ix_order_created (created_at),
  CONSTRAINT fk_order_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_order_address FOREIGN KEY (delivery_address_id) REFERENCES txn_delivery_address (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Status history for an order, from the legacy transaction log and new events.
-- Columns:
--   actor_id: NULL when the gateway or system changed it
CREATE TABLE log_order_status (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  order_id bigint unsigned NOT NULL,
  from_status varchar(20) DEFAULT NULL,
  to_status varchar(20) NOT NULL,
  actor_id bigint unsigned DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uq_order_status_legacy (legacy_id),
  KEY ix_order_status_order (order_id,created_at),
  KEY fk_orderlog_actor (actor_id),
  CONSTRAINT fk_orderlog_actor FOREIGN KEY (actor_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_orderlog_order FOREIGN KEY (order_id) REFERENCES txn_order (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   account_id: NULL until the visitor signs in
--   session_id: visitor cookie, for people who are not signed in
CREATE TABLE txn_cart (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  account_id bigint unsigned DEFAULT NULL,
  session_id varchar(64) DEFAULT NULL,
  status enum('open','checked_out','abandoned') NOT NULL DEFAULT 'open',
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_cart_legacy (legacy_id),
  KEY ix_cart_account (account_id,status),
  KEY ix_cart_session (session_id,status),
  CONSTRAINT fk_cart_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   price_id: the cnt_price row in view when added
CREATE TABLE txn_cart_item (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  cart_id bigint unsigned NOT NULL,
  item_id bigint unsigned NOT NULL,
  price_id bigint unsigned DEFAULT NULL,
  quantity smallint unsigned NOT NULL DEFAULT '1',
  required_participation tinyint(1) NOT NULL DEFAULT '0',
  legacy_id bigint unsigned DEFAULT NULL,
  added_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_cart_item_legacy (legacy_id),
  KEY ix_cart_item_cart (cart_id),
  KEY fk_cartitem_item (item_id),
  KEY fk_cartitem_price (price_id),
  CONSTRAINT fk_cartitem_cart FOREIGN KEY (cart_id) REFERENCES txn_cart (id),
  CONSTRAINT fk_cartitem_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_cartitem_price FOREIGN KEY (price_id) REFERENCES cnt_price (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   name: internal name, for example "Monsoon 2027, 20 percent"
--   public_label: what the customer sees: "Monsoon sale"
--   effect_type: Effect. Exactly one of the three, with the values it needs (CHECK below).
--   value_percent: percent_off: 0.01 to 100
--   value_inr: amount_off or fixed_price, in rupees
--   value_usd: the same in dollars; NULL means not offered in USD
--   applies_to_price_kind: Applies to which price the item is sold at.
--   valid_from: Validity window. valid_to NULL means open-ended.
--   min_order_inr: Constraints on the cart or the order. NULL means no limit. the cart must total at least this, before discount
--   min_quantity: total units across the cart
--   min_distinct_items: different eligible items in the cart
--   max_discount_inr: cap on what this discount may take off, in rupees
--   max_uses_total: across all customers, all codes
--   max_uses_per_account: per customer
--   max_per_order: how many times this discount may apply in one order
--   stacking: Combining with other discounts.
--   priority: lower applies first when several are eligible
--   item_scope: Scope of items. 'all_items' means every item except the excluded ones. 'listed_items' means only the linked ones.
--   legacy_coupon_id: txn_coupon.id this was migrated from
CREATE TABLE txn_discount (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  name varchar(160) NOT NULL,
  public_label varchar(160) DEFAULT NULL,
  description varchar(1000) DEFAULT NULL,
  kind enum('automatic','coupon') NOT NULL,
  status enum('draft','active','paused','archived') NOT NULL DEFAULT 'draft',
  effect_type enum('percent_off','amount_off','fixed_price') NOT NULL,
  value_percent decimal(5,2) DEFAULT NULL,
  value_inr decimal(10,2) DEFAULT NULL,
  value_usd decimal(10,2) DEFAULT NULL,
  applies_to_price_kind enum('fresh','renewal','both') NOT NULL DEFAULT 'fresh',
  valid_from datetime NOT NULL,
  valid_to datetime DEFAULT NULL,
  min_order_inr decimal(10,2) DEFAULT NULL,
  min_order_usd decimal(10,2) DEFAULT NULL,
  min_quantity smallint unsigned DEFAULT NULL,
  min_distinct_items smallint unsigned DEFAULT NULL,
  max_discount_inr decimal(10,2) DEFAULT NULL,
  max_discount_usd decimal(10,2) DEFAULT NULL,
  max_uses_total int unsigned DEFAULT NULL,
  max_uses_per_account smallint unsigned DEFAULT NULL,
  max_per_order tinyint unsigned NOT NULL DEFAULT '1',
  stacking enum('alone','with_others') NOT NULL DEFAULT 'alone',
  priority smallint unsigned NOT NULL DEFAULT '100',
  item_scope enum('all_items','listed_items') NOT NULL DEFAULT 'listed_items',
  created_by bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  archived_at datetime DEFAULT NULL,
  legacy_coupon_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_discount_legacy_coupon (legacy_coupon_id),
  KEY ix_discount_status_window (status,valid_from,valid_to),
  KEY ix_discount_kind (kind,status),
  KEY fk_disc_created_by (created_by),
  CONSTRAINT fk_disc_created_by FOREIGN KEY (created_by) REFERENCES usr_accounts (id),
  CONSTRAINT ck_disc_cap_percent CHECK (((effect_type <> 'percent_off') or (max_discount_usd is null) or (max_discount_inr is not null))),
  CONSTRAINT ck_disc_max_per_order CHECK ((max_per_order >= 1)),
  CONSTRAINT ck_disc_min_uses CHECK (((max_uses_per_account is null) or (max_uses_total is null) or (max_uses_per_account <= max_uses_total))),
  CONSTRAINT ck_disc_percent CHECK (((effect_type <> 'percent_off') or ((value_percent > 0) and (value_percent <= 100)))),
  CONSTRAINT ck_disc_percent_has_no_amount CHECK (((effect_type <> 'percent_off') or ((value_inr is null) and (value_usd is null)))),
  CONSTRAINT ck_disc_usd_pair CHECK (((value_usd is null) or (effect_type = 'percent_off') or (value_inr is not null))),
  CONSTRAINT ck_disc_value_inr CHECK (((effect_type = 'percent_off') or (value_inr is not null))),
  CONSTRAINT ck_disc_window CHECK (((valid_to is null) or (valid_to > valid_from)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- A named list of customers. Used when the audience is chosen by hand, for example a batch of invited students.
CREATE TABLE txn_discount_account (
  discount_id bigint unsigned NOT NULL,
  account_id bigint unsigned NOT NULL,
  added_by bigint unsigned DEFAULT NULL,
  added_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (discount_id,account_id),
  KEY ix_disc_account_account (account_id),
  KEY fk_disc_account_added_by (added_by),
  CONSTRAINT fk_disc_account_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_disc_account_added_by FOREIGN KEY (added_by) REFERENCES usr_accounts (id),
  CONSTRAINT fk_disc_account_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Rules about the customer. A discount with no audience rule is open to everyone.
-- Several rules combine with AND. For example: returning_customer AND has_purchased item 442.
-- Columns:
--   item_id: for the two purchase rules
--   dimension_code: for profile_interest, learning_state, country
--   value_code: the value to match, for example mohiniyattam or IN
CREATE TABLE txn_discount_audience (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  discount_id bigint unsigned NOT NULL,
  rule enum('new_customer','returning_customer','has_purchased_item','has_not_purchased_item','profile_interest','learning_state','country') NOT NULL,
  item_id bigint unsigned DEFAULT NULL,
  dimension_code varchar(60) DEFAULT NULL,
  value_code varchar(120) DEFAULT NULL,
  PRIMARY KEY (id),
  KEY ix_disc_audience_discount (discount_id),
  KEY fk_disc_audience_item (item_id),
  CONSTRAINT fk_disc_audience_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT fk_disc_audience_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT ck_disc_audience_item CHECK (((rule not in ('has_purchased_item','has_not_purchased_item')) or (item_id is not null)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Categories the discount covers, for example every Kathak class. A category holds many items and an item sits
-- in many categories, so this is a second many-to-many link beside txn_discount_item. Mode works the same way:
-- an excluded category removes its items, unless an item is listed as included on its own.
CREATE TABLE txn_discount_category (
  discount_id bigint unsigned NOT NULL,
  category_id smallint unsigned NOT NULL,
  mode enum('include','exclude') NOT NULL DEFAULT 'include',
  PRIMARY KEY (discount_id,category_id),
  KEY ix_discount_category_category (category_id,mode),
  CONSTRAINT fk_disc_category_category FOREIGN KEY (category_id) REFERENCES dim_category (id),
  CONSTRAINT fk_disc_category_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Each code is unique across the whole table, so a typed code finds exactly one offer.
-- code is stored in upper case; the application upper-cases input before lookup.
-- Columns:
--   max_uses: this code only; NULL means no limit
--   times_used: kept in step by the application, inside a transaction
CREATE TABLE txn_discount_code (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  discount_id bigint unsigned NOT NULL,
  code varchar(40) NOT NULL,
  max_uses int unsigned DEFAULT NULL,
  times_used int unsigned NOT NULL DEFAULT '0',
  is_active tinyint(1) NOT NULL DEFAULT '1',
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  legacy_coupon_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_discount_code (code),
  KEY ix_discount_code_discount (discount_id),
  CONSTRAINT fk_disc_code_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT ck_disc_code_upper CHECK ((code = upper(code))),
  CONSTRAINT ck_disc_code_uses CHECK (((max_uses is null) or (times_used <= max_uses)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Items the discount covers (mode include) or never covers (mode exclude). Many-to-many: one discount
-- covers many items, and one item is in many discounts. An item is a course, a collection of courses,
-- an album, a product, or any other cart item, because they are all cnt_item.
CREATE TABLE txn_discount_item (
  discount_id bigint unsigned NOT NULL,
  item_id bigint unsigned NOT NULL,
  mode enum('include','exclude') NOT NULL DEFAULT 'include',
  PRIMARY KEY (discount_id,item_id),
  KEY ix_discount_item_item (item_id,mode),
  CONSTRAINT fk_disc_item_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT fk_disc_item_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- One row each time a discount is applied to a real order. This is the record that counts usage limits.
-- It is written when the order is paid, not when the cart shows the price, so abandoned carts don't use up a limit.
-- Columns:
--   code_id: NULL for automatic discounts
--   status: reversed when the order is refunded or cancelled
CREATE TABLE txn_discount_redemption (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  discount_id bigint unsigned NOT NULL,
  code_id bigint unsigned DEFAULT NULL,
  order_id bigint unsigned NOT NULL,
  account_id bigint unsigned NOT NULL,
  amount_inr decimal(10,2) NOT NULL,
  amount_usd decimal(10,2) DEFAULT NULL,
  status enum('applied','reversed') NOT NULL DEFAULT 'applied',
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_redemption_discount (discount_id,status),
  KEY ix_redemption_account (account_id,discount_id,status),
  KEY ix_redemption_order (order_id),
  KEY fk_redemption_code (code_id),
  CONSTRAINT fk_redemption_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_redemption_code FOREIGN KEY (code_id) REFERENCES txn_discount_code (id),
  CONSTRAINT fk_redemption_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT fk_redemption_order FOREIGN KEY (order_id) REFERENCES txn_order (id),
  CONSTRAINT ck_redemption_amount CHECK ((amount_inr >= 0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Time windows within the validity period, for example a weekday evening offer. A discount with no window
-- rows applies at any time. Several rows make several windows. Times are in the store's time zone.
-- Columns:
--   weekdays: bitmask: Monday 1, Tuesday 2 ... Sunday 64; 127 = all days
CREATE TABLE txn_discount_window (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  discount_id bigint unsigned NOT NULL,
  weekdays tinyint unsigned NOT NULL DEFAULT '127',
  start_time time NOT NULL DEFAULT '00:00:00',
  end_time time NOT NULL DEFAULT '23:59:59',
  timezone varchar(40) NOT NULL DEFAULT 'Asia/Kolkata',
  PRIMARY KEY (id),
  KEY ix_disc_window_discount (discount_id),
  CONSTRAINT fk_disc_window_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT ck_disc_window_days CHECK ((weekdays between 1 and 127)),
  CONSTRAINT ck_disc_window_times CHECK ((end_time > start_time))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- One row per item bought. The price used is kept as a snapshot, so later price changes
-- don't alter what the customer paid.
-- Columns:
--   price_id: cnt_price row used
--   line_total_inr: before tax
--   tax_label: for example GST
--   tax_rate_percent: rate applied, NULL when the line is untaxed
CREATE TABLE txn_order_item (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  order_id bigint unsigned NOT NULL,
  item_id bigint unsigned NOT NULL,
  price_id bigint unsigned DEFAULT NULL,
  price_kind enum('fresh','renewal') NOT NULL DEFAULT 'fresh',
  quantity smallint unsigned NOT NULL DEFAULT '1',
  unit_price_inr decimal(10,2) NOT NULL,
  unit_price_usd decimal(10,2) DEFAULT NULL,
  line_total_inr decimal(10,2) NOT NULL,
  line_total_usd decimal(10,2) DEFAULT NULL,
  tax_label varchar(40) DEFAULT NULL,
  tax_rate_percent decimal(5,2) DEFAULT NULL,
  tax_inr decimal(10,2) NOT NULL DEFAULT '0.00',
  tax_usd decimal(10,2) DEFAULT NULL,
  validity_value smallint unsigned DEFAULT NULL,
  validity_unit enum('days','months','years','lifetime') DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_order_item_legacy (legacy_id),
  KEY ix_order_item_order (order_id),
  KEY ix_order_item_item (item_id),
  KEY fk_orderitem_price (price_id),
  CONSTRAINT fk_orderitem_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_orderitem_order FOREIGN KEY (order_id) REFERENCES txn_order (id),
  CONSTRAINT fk_orderitem_price FOREIGN KEY (price_id) REFERENCES cnt_price (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Access granted by an order. Renewal eligibility is read from here (ADR-008): a renewal price
-- is shown only once access has ended. Access ends automatically when access_end passes.
-- Columns:
--   access_end: NULL for lifetime access
CREATE TABLE txn_entitlement (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  account_id bigint unsigned NOT NULL,
  item_id bigint unsigned NOT NULL,
  order_item_id bigint unsigned DEFAULT NULL,
  access_start datetime NOT NULL,
  access_end datetime DEFAULT NULL,
  status enum('active','expired','revoked') NOT NULL DEFAULT 'active',
  revoked_by bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_entitlement_account_item (account_id,item_id,status),
  KEY ix_entitlement_expiry (status,access_end),
  KEY ix_entitlement_order_item (order_item_id),
  KEY fk_entitle_item (item_id),
  KEY fk_entitle_revoked_by (revoked_by),
  KEY ix_entitlement_created (created_at),
  CONSTRAINT fk_entitle_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_entitle_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_entitle_order_item FOREIGN KEY (order_item_id) REFERENCES txn_order_item (id),
  CONSTRAINT fk_entitle_revoked_by FOREIGN KEY (revoked_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Which discounts an order used, with the total they took off. A discount can apply more than once
-- (max_per_order), so one order can have several rows for the same discount, each with its own redemption.
CREATE TABLE txn_order_discount (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  order_id bigint unsigned NOT NULL,
  discount_id bigint unsigned NOT NULL,
  redemption_id bigint unsigned DEFAULT NULL,
  amount_inr decimal(10,2) NOT NULL,
  amount_usd decimal(10,2) DEFAULT NULL,
  PRIMARY KEY (id),
  KEY ix_order_discount_order (order_id),
  KEY ix_order_discount_discount (discount_id),
  KEY fk_order_discount_redemption (redemption_id),
  CONSTRAINT fk_order_discount_discount FOREIGN KEY (discount_id) REFERENCES txn_discount (id),
  CONSTRAINT fk_order_discount_order FOREIGN KEY (order_id) REFERENCES txn_order (id),
  CONSTRAINT fk_order_discount_redemption FOREIGN KEY (redemption_id) REFERENCES txn_discount_redemption (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- The discount on each order line. This is what refunds and the revenue split use: a refund returns the
-- discount share of that line, and a payout is calculated on the amount after discount.
CREATE TABLE txn_order_item_discount (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  order_item_id bigint unsigned NOT NULL,
  order_discount_id bigint unsigned NOT NULL,
  amount_inr decimal(10,2) NOT NULL,
  amount_usd decimal(10,2) DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_order_item_discount (order_item_id,order_discount_id),
  KEY ix_order_item_discount_od (order_discount_id),
  CONSTRAINT fk_oid_order_discount FOREIGN KEY (order_discount_id) REFERENCES txn_order_discount (id),
  CONSTRAINT fk_oid_order_item FOREIGN KEY (order_item_id) REFERENCES txn_order_item (id),
  CONSTRAINT ck_oid_amount CHECK ((amount_inr >= 0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Each attempt to pay. An order can have several (a failed try, then a success).
-- Columns:
--   gateway: free text, the gateway is not decided
--   legacy_gateway_status: legacy payment_status as it was
CREATE TABLE txn_payment (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  order_id bigint unsigned NOT NULL,
  gateway varchar(30) NOT NULL,
  gateway_order_id varchar(100) DEFAULT NULL,
  gateway_payment_id varchar(100) DEFAULT NULL,
  status enum('pending','completed','failed','refunded') NOT NULL DEFAULT 'pending',
  amount decimal(10,2) NOT NULL,
  currency char(3) NOT NULL,
  legacy_gateway_status varchar(40) DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_payment_gateway_ref (gateway,gateway_payment_id),
  UNIQUE KEY uq_payment_legacy (legacy_id),
  KEY ix_payment_order (order_id),
  CONSTRAINT fk_payment_order FOREIGN KEY (order_id) REFERENCES txn_order (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   reference: the gateway's or bank's refund reference
--   took_access: access was taken away with this refund
--   actor_id: NULL for refunds from the old site
CREATE TABLE txn_refund (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  order_id bigint unsigned NOT NULL,
  amount decimal(10,2) NOT NULL,
  currency char(3) NOT NULL,
  reason varchar(500) NOT NULL,
  reference varchar(100) DEFAULT NULL,
  took_access tinyint(1) NOT NULL DEFAULT '0',
  actor_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_refund_created (created_at),
  KEY ix_refund_order (order_id),
  KEY fk_refund_actor (actor_id),
  CONSTRAINT fk_refund_actor FOREIGN KEY (actor_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_refund_order FOREIGN KEY (order_id) REFERENCES txn_order (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- One row per parcel sent for an order. The legacy shipping and delivery tables are joined
-- on purchase_id when they are loaded.
-- Columns:
--   proof_image_key: delivery photo, in object storage
CREATE TABLE txn_shipment (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  order_id bigint unsigned NOT NULL,
  address_id bigint unsigned DEFAULT NULL,
  shipped_on date DEFAULT NULL,
  tracking_number varchar(100) DEFAULT NULL,
  delivered_on date DEFAULT NULL,
  proof_image_key varchar(500) DEFAULT NULL,
  status enum('preparing','shipped','delivered','returned') NOT NULL DEFAULT 'preparing',
  legacy_id bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_shipment_legacy (legacy_id),
  KEY ix_shipment_order (order_id),
  KEY fk_shipment_address (address_id),
  CONSTRAINT fk_shipment_address FOREIGN KEY (address_id) REFERENCES txn_delivery_address (id),
  CONSTRAINT fk_shipment_order FOREIGN KEY (order_id) REFERENCES txn_order (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
