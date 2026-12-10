-- 034_drop_passwords.sql: customers sign in like admins, with their email and a one-time code sent to it.
-- No one signs in with a password, so nothing stores one. Decided 2026-12-10.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
--   usr_accounts.password_hash   always empty: the old site's unsalted MD5 hashes were never carried over.
--   password_reset.initiate      there is no password to reset. Taken out of every policy, then removed.
--
-- The Support policy's description mentioned password resets; it now says what Support does.

ALTER TABLE usr_accounts DROP COLUMN password_hash;

DELETE pp FROM usr_policy_permissions pp
JOIN usr_permissions p ON p.id = pp.permission_id
WHERE p.code = 'password_reset.initiate';

DELETE FROM usr_permissions WHERE code = 'password_reset.initiate';

UPDATE usr_policies SET description = 'Look up and help customers: their details, orders and access. No bank details or refunds.'
 WHERE code = 'support';
