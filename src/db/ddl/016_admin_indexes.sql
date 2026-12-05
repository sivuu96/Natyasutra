-- 016_admin_indexes.sql: indexes for the admin's list pages and reports.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
-- Each admin list shows the newest rows first, often with no other filter. Without an index on the
-- sort column, MySQL reads and sorts the whole table for every page. These let it read just the page.
-- migrate.py runs this file once (it is recorded in schema_migrations). ADD INDEX is an online
-- operation in InnoDB, so the tables stay readable and writable while it runs.

-- Catalogue lists (classes, music, galleries, products, articles, media): one kind, newest change first.
ALTER TABLE cnt_item ADD INDEX ix_item_kind_updated (kind, updated_at);

-- Orders list with no status filter, and the sales reports, which select a date range.
ALTER TABLE txn_order ADD INDEX ix_order_created (created_at);

-- Customers list, newest first.
ALTER TABLE usr_accounts ADD INDEX ix_accounts_created (created_at);

-- Access list, newest first.
ALTER TABLE txn_entitlement ADD INDEX ix_entitlement_created (created_at);

-- Reviews waiting for a decision, and the Home to-do count.
ALTER TABLE eng_rating_review ADD INDEX ix_rating_status (moderation_status, created_at);

-- Activity pages: every admin's changes, and every content change, newest first.
ALTER TABLE log_admin_actions ADD INDEX ix_admin_created (created_at);
ALTER TABLE log_content_changes ADD INDEX ix_ccl_created (created_at);
