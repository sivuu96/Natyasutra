-- 030_customer_sessions.sql: where a customer is signed in, one machine at a time (2026-12-09).
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
--
-- The site signs customers in. Each sign-in is a row here, so the rule is kept in the database the
-- site and the admin share (review of 2026-12-09):
--   - With cfg_setting one_device_sign_in = 1 (the default), a new sign-in ends the customer's other
--     sessions (end_reason 'newer_sign_in'): the newest sign-in wins, so nobody is locked out by a
--     lost or old machine. 0 lets a customer stay signed in on several machines.
--   - The site keeps a random token in its cookie and stores only its SHA-256 here (token_hash). On
--     each request it looks the token up; a session with ended_at set is signed out.
--   - Staff see a customer's sessions in the admin (Customers > Sign-ins) and can sign one out
--     (end_reason 'staff', ended_by). Admin staff are not limited: their sign-in is separate.
-- The rules are in admin/app/customer_sessions.py, for the site to use as well.

CREATE TABLE usr_customer_session (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id    BIGINT UNSIGNED NOT NULL,
  token_hash    CHAR(64) NOT NULL,
  user_agent    VARCHAR(255) NULL,
  ip            VARCHAR(45) NULL,
  started_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_seen_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  ended_at      DATETIME NULL,
  end_reason    ENUM('signed_out','newer_sign_in','staff','expired') NULL,
  ended_by      BIGINT UNSIGNED NULL,                 -- the admin who signed it out
  PRIMARY KEY (id),
  UNIQUE KEY uq_customer_session_token (token_hash),
  KEY ix_customer_session_account (account_id, ended_at),
  CONSTRAINT fk_customer_session_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_customer_session_ended_by FOREIGN KEY (ended_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO cfg_setting (code, int_value) VALUES ('one_device_sign_in', 1);
