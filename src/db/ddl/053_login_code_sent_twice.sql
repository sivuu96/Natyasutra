-- Signing in: the same right code sent twice by one browser (a double click while the page is slow)
-- signs in again instead of failing (review, 2026-12-13). The code remembers a hash of a random key
-- kept in the browser's session when the code was asked for, and when it signed someone in.

ALTER TABLE usr_login_pins
  ADD COLUMN browser_key_hash char(64) NULL AFTER used_at,
  ADD COLUMN signed_in_at datetime NULL AFTER browser_key_hash;

-- The second send is logged as its own outcome, so the log shows it happened.
ALTER TABLE log_login_attempts
  MODIFY outcome enum('pin_sent','pin_ok','pin_ok_again','pin_wrong','pin_expired','pin_locked','unknown_account',
                      'not_admin','suspended','signed_out') NOT NULL;
