-- 007_commerce.sql: phase 3. Physical products, carts, orders, payments, coupons, entitlements,
-- delivery and the order status history.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
-- Sources: legacy tb_product, tb_product_cost (prices go to cnt_price), tb_product_delivery,
--          tb_cart, tb_coupon, tb_coupon_link, tb_coupon_student_link, tb_delivery_address,
--          tb_shipping_details, tb_delivery_details, tb_purchase_new, tb_purchase_items,
--          tb_transaction_log, payment.
-- Model: studio/docs/content-model.md (prd_, txn_), adr-log.md (ADR-001, ADR-008).
--
-- Data note: the dump has no rows in tb_purchase_new, tb_purchase_items or tb_transaction_log.
-- These tables are designed from their columns and tested on generated data only.
-- Product images and videos use cnt_media and cnt_item_media (no new tables).
-- Prices of products use cnt_price (no new table).
--
-- Legacy transaction_status codes (business answer): 1 initiated, 2 proceed to payment gateway
-- (completed in the same browser window), 3 success, 4 failure, 6 refunded.
-- Legacy coupon discount_type (business answer): 1 is a percentage of the product price,
-- 2 is a fixed amount.
--
-- Tax: stored on each order line as a rate and an amount, and summed on the order. The legacy
-- tables had no tax field. How tax is worked out (rate per item, and whether prices include it)
-- is decided by the app, and the rate and amount used are kept here as a snapshot.
-- The payment gateway is not decided. txn_payment.gateway is free text, so any gateway fits.

-- ---------- Physical products ----------

-- A physical product is a cnt_item of kind 'product'. This table holds what only a product has.
CREATE TABLE prd_product (
  item_id           BIGINT UNSIGNED NOT NULL,
  sku               VARCHAR(40) NOT NULL,           -- legacy p_code, for example NS01/2021
  weight_g          INT UNSIGNED NULL,
  length_mm         INT UNSIGNED NULL,
  breadth_mm        INT UNSIGNED NULL,
  height_mm         INT UNSIGNED NULL,
  page_count        SMALLINT UNSIGNED NULL,
  legacy_id         BIGINT UNSIGNED NULL,
  PRIMARY KEY (item_id),
  UNIQUE KEY uq_product_sku (sku),
  UNIQUE KEY uq_product_legacy (legacy_id),
  CONSTRAINT fk_prdprod_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Carts ----------

CREATE TABLE txn_cart (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id      BIGINT UNSIGNED NULL,           -- NULL until the visitor signs in
  session_id      VARCHAR(64) NULL,               -- visitor cookie, for people who are not signed in
  status          ENUM('open','checked_out','abandoned') NOT NULL DEFAULT 'open',
  legacy_id       BIGINT UNSIGNED NULL,
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_cart_legacy (legacy_id),
  KEY ix_cart_account (account_id, status),
  KEY ix_cart_session (session_id, status),
  CONSTRAINT fk_cart_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE txn_cart_item (
  id                      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  cart_id                 BIGINT UNSIGNED NOT NULL,
  item_id                 BIGINT UNSIGNED NOT NULL,
  price_id                BIGINT UNSIGNED NULL,      -- the cnt_price row in view when added
  quantity                SMALLINT UNSIGNED NOT NULL DEFAULT 1,
  required_participation  TINYINT(1) NOT NULL DEFAULT 0,
  legacy_id               BIGINT UNSIGNED NULL,
  added_at                DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_cart_item_legacy (legacy_id),
  KEY ix_cart_item_cart (cart_id),
  CONSTRAINT fk_cartitem_cart FOREIGN KEY (cart_id) REFERENCES txn_cart (id),
  CONSTRAINT fk_cartitem_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_cartitem_price FOREIGN KEY (price_id) REFERENCES cnt_price (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Orders ----------

-- One order per checkout. Amounts are stored in both currencies, as the legacy table did.
CREATE TABLE txn_order (
  id                       BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id               BIGINT UNSIGNED NOT NULL,
  order_number            VARCHAR(40) NOT NULL,      -- human-readable, shown to the customer
  status                   ENUM('initiated','at_gateway','paid','failed','refunded','cancelled') NOT NULL DEFAULT 'initiated',
  currency                 CHAR(3) NOT NULL DEFAULT 'INR',
  subtotal_inr             DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  subtotal_usd             DECIMAL(10,2) NULL,
  discount_inr             DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  discount_usd             DECIMAL(10,2) NULL,
  tax_inr                  DECIMAL(10,2) NOT NULL DEFAULT 0.00,   -- sum of the order lines' tax
  tax_usd                  DECIMAL(10,2) NULL,
  total_inr                DECIMAL(10,2) NOT NULL DEFAULT 0.00,   -- what the customer pays: subtotal - discount + tax
  total_usd                DECIMAL(10,2) NULL,
  refunded_inr             DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  refunded_usd             DECIMAL(10,2) NULL,
  coupon_id                BIGINT UNSIGNED NULL,
  delivery_address_id      BIGINT UNSIGNED NULL,
  legacy_status_code       TINYINT UNSIGNED NULL,     -- legacy transaction_status as it was
  legacy_id                BIGINT UNSIGNED NULL,
  created_at               DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at               DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_order_number (order_number),
  UNIQUE KEY uq_order_legacy (legacy_id),
  KEY ix_order_account (account_id, created_at),
  KEY ix_order_status (status, created_at),
  CONSTRAINT fk_order_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- One row per item bought. The price used is kept as a snapshot, so later price changes
-- don't alter what the customer paid.
CREATE TABLE txn_order_item (
  id                       BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id                 BIGINT UNSIGNED NOT NULL,
  item_id                  BIGINT UNSIGNED NOT NULL,
  price_id                 BIGINT UNSIGNED NULL,      -- cnt_price row used
  price_kind               ENUM('fresh','renewal') NOT NULL DEFAULT 'fresh',
  quantity                 SMALLINT UNSIGNED NOT NULL DEFAULT 1,
  unit_price_inr           DECIMAL(10,2) NOT NULL,
  unit_price_usd           DECIMAL(10,2) NULL,
  line_total_inr           DECIMAL(10,2) NOT NULL,     -- before tax
  line_total_usd           DECIMAL(10,2) NULL,
  tax_label                VARCHAR(40) NULL,           -- for example GST
  tax_rate_percent         DECIMAL(5,2) NULL,          -- rate applied, NULL when the line is untaxed
  tax_inr                  DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  tax_usd                  DECIMAL(10,2) NULL,
  validity_value           SMALLINT UNSIGNED NULL,
  validity_unit            ENUM('days','months','years','lifetime') NULL,
  legacy_id                BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_order_item_legacy (legacy_id),
  KEY ix_order_item_order (order_id),
  KEY ix_order_item_item (item_id),
  CONSTRAINT fk_orderitem_order FOREIGN KEY (order_id) REFERENCES txn_order (id),
  CONSTRAINT fk_orderitem_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_orderitem_price FOREIGN KEY (price_id) REFERENCES cnt_price (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Each attempt to pay. An order can have several (a failed try, then a success).
CREATE TABLE txn_payment (
  id                     BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id               BIGINT UNSIGNED NOT NULL,
  gateway                VARCHAR(30) NOT NULL,        -- free text, the gateway is not decided
  gateway_order_id       VARCHAR(100) NULL,
  gateway_payment_id     VARCHAR(100) NULL,
  status                 ENUM('pending','completed','failed','refunded') NOT NULL DEFAULT 'pending',
  amount                 DECIMAL(10,2) NOT NULL,
  currency               CHAR(3) NOT NULL,
  legacy_gateway_status  VARCHAR(40) NULL,            -- legacy payment_status as it was
  legacy_id              BIGINT UNSIGNED NULL,
  created_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_payment_gateway_ref (gateway, gateway_payment_id),
  UNIQUE KEY uq_payment_legacy (legacy_id),
  KEY ix_payment_order (order_id),
  CONSTRAINT fk_payment_order FOREIGN KEY (order_id) REFERENCES txn_order (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Status history for an order, from the legacy transaction log and new events.
CREATE TABLE log_order_status (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id     BIGINT UNSIGNED NOT NULL,
  from_status  VARCHAR(20) NULL,
  to_status    VARCHAR(20) NOT NULL,
  actor_id     BIGINT UNSIGNED NULL,                  -- NULL when the gateway or system changed it
  legacy_id    BIGINT UNSIGNED NULL,
  created_at   DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uq_order_status_legacy (legacy_id),
  KEY ix_order_status_order (order_id, created_at),
  CONSTRAINT fk_orderlog_order FOREIGN KEY (order_id) REFERENCES txn_order (id),
  CONSTRAINT fk_orderlog_actor FOREIGN KEY (actor_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Access granted by an order. Renewal eligibility is read from here (ADR-008): a renewal price
-- is shown only once access has ended. Access ends automatically when access_end passes.
CREATE TABLE txn_entitlement (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id      BIGINT UNSIGNED NOT NULL,
  item_id         BIGINT UNSIGNED NOT NULL,
  order_item_id   BIGINT UNSIGNED NULL,
  access_start    DATETIME NOT NULL,
  access_end      DATETIME NULL,                      -- NULL for lifetime access
  status          ENUM('active','expired','revoked') NOT NULL DEFAULT 'active',
  revoked_by      BIGINT UNSIGNED NULL,
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_entitlement_account_item (account_id, item_id, status),
  KEY ix_entitlement_expiry (status, access_end),
  KEY ix_entitlement_order_item (order_item_id),
  CONSTRAINT fk_entitle_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_entitle_item FOREIGN KEY (item_id) REFERENCES cnt_item (id),
  CONSTRAINT fk_entitle_order_item FOREIGN KEY (order_item_id) REFERENCES txn_order_item (id),
  CONSTRAINT fk_entitle_revoked_by FOREIGN KEY (revoked_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Coupons ----------

CREATE TABLE txn_coupon (
  id                   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code                 VARCHAR(40) NOT NULL,
  title                VARCHAR(255) NULL,
  description          VARCHAR(500) NULL,
  discount_type        ENUM('percent','amount') NOT NULL,   -- legacy 1 = percent of the product price, 2 = fixed amount
  discount_percent     DECIMAL(5,2) NULL,                   -- used when discount_type is 'percent'
  discount_cap_inr     DECIMAL(10,2) NULL,
  discount_cap_usd     DECIMAL(10,2) NULL,
  discount_amount_inr  DECIMAL(10,2) NULL,                  -- used when discount_type is 'amount'
  discount_amount_usd  DECIMAL(10,2) NULL,
  valid_from           DATETIME NULL,
  valid_to             DATETIME NULL,
  max_uses_total       INT UNSIGNED NULL,               -- NULL means no limit
  max_uses_per_account SMALLINT UNSIGNED NULL,
  audience             ENUM('everyone','assigned') NOT NULL DEFAULT 'everyone',  -- legacy coupon_for
  status               ENUM('draft','active','inactive','deleted') NOT NULL DEFAULT 'draft',
  legacy_id            BIGINT UNSIGNED NULL,
  created_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_coupon_code (code),
  UNIQUE KEY uq_coupon_legacy (legacy_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Which items a coupon applies to. Empty means the coupon applies to nothing.
CREATE TABLE txn_coupon_item (
  coupon_id   BIGINT UNSIGNED NOT NULL,
  item_id     BIGINT UNSIGNED NOT NULL,
  legacy_id   BIGINT UNSIGNED NULL,
  PRIMARY KEY (coupon_id, item_id),
  UNIQUE KEY uq_coupon_item_legacy (legacy_id),
  KEY ix_coupon_item_item (item_id),
  CONSTRAINT fk_couponitem_coupon FOREIGN KEY (coupon_id) REFERENCES txn_coupon (id),
  CONSTRAINT fk_couponitem_item FOREIGN KEY (item_id) REFERENCES cnt_item (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Coupons given to specific accounts, and the record of each use.
-- Legacy tb_coupon_student_link: status 1 = given, 2 = used.
CREATE TABLE txn_coupon_account (
  coupon_id   BIGINT UNSIGNED NOT NULL,
  account_id  BIGINT UNSIGNED NOT NULL,
  status      ENUM('given','used') NOT NULL DEFAULT 'given',
  used_at     DATETIME NULL,
  order_id    BIGINT UNSIGNED NULL,
  legacy_id   BIGINT UNSIGNED NULL,
  PRIMARY KEY (coupon_id, account_id),
  UNIQUE KEY uq_coupon_account_legacy (legacy_id),
  KEY ix_coupon_account_account (account_id),
  CONSTRAINT fk_couponacct_coupon FOREIGN KEY (coupon_id) REFERENCES txn_coupon (id),
  CONSTRAINT fk_couponacct_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_couponacct_order FOREIGN KEY (order_id) REFERENCES txn_order (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ---------- Delivery of physical products ----------

-- Where a customer wants products sent. Chosen at checkout, kept for reuse.
CREATE TABLE txn_delivery_address (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id         BIGINT UNSIGNED NOT NULL,
  recipient_name     VARCHAR(255) NOT NULL,
  phone_country_code VARCHAR(8) NULL,
  phone              VARCHAR(20) NULL,
  alternate_phone    VARCHAR(20) NULL,
  address_line       VARCHAR(500) NOT NULL,
  landmark           VARCHAR(255) NULL,
  city               VARCHAR(120) NULL,
  country_id         SMALLINT UNSIGNED NULL,
  state_id           SMALLINT UNSIGNED NULL,
  state_text         VARCHAR(120) NULL,
  pincode            VARCHAR(12) NULL,
  is_active          TINYINT(1) NOT NULL DEFAULT 1,
  legacy_id          BIGINT UNSIGNED NULL,
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_delivery_address_legacy (legacy_id),
  KEY ix_delivery_address_account (account_id, is_active),
  CONSTRAINT fk_deladdr_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_deladdr_country FOREIGN KEY (country_id) REFERENCES dim_countries (id),
  CONSTRAINT fk_deladdr_state FOREIGN KEY (state_id) REFERENCES dim_states (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- One row per parcel sent for an order. The legacy shipping and delivery tables are joined
-- on purchase_id when they are loaded.
CREATE TABLE txn_shipment (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id         BIGINT UNSIGNED NOT NULL,
  address_id       BIGINT UNSIGNED NULL,
  shipped_on       DATE NULL,
  tracking_number  VARCHAR(100) NULL,
  delivered_on     DATE NULL,
  proof_image_key  VARCHAR(500) NULL,                -- delivery photo, in object storage
  status           ENUM('preparing','shipped','delivered','returned') NOT NULL DEFAULT 'preparing',
  legacy_id        BIGINT UNSIGNED NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_shipment_legacy (legacy_id),
  KEY ix_shipment_order (order_id),
  CONSTRAINT fk_shipment_order FOREIGN KEY (order_id) REFERENCES txn_order (id),
  CONSTRAINT fk_shipment_address FOREIGN KEY (address_id) REFERENCES txn_delivery_address (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Foreign keys from txn_order to tables created later in this file.
ALTER TABLE txn_order
  ADD CONSTRAINT fk_order_coupon FOREIGN KEY (coupon_id) REFERENCES txn_coupon (id),
  ADD CONSTRAINT fk_order_address FOREIGN KEY (delivery_address_id) REFERENCES txn_delivery_address (id);
