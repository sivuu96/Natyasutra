-- 001_auth.sql: accounts, roles, PIN login, contributors and audit logs.
-- Target: MySQL 8.0+, InnoDB, utf8mb4. Source: studio/docs/auth-rbac.md.

CREATE TABLE usr_accounts (
  id                 BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  email              VARCHAR(255) NOT NULL,
  phone              VARCHAR(20) NULL,
  password_hash      VARCHAR(255) NULL,            -- NULL until the account sets one; admins sign in by PIN
  status             ENUM('pending','active','suspended','closed') NOT NULL DEFAULT 'pending',
  email_verified_at  DATETIME NULL,
  last_login_at      DATETIME NULL,
  legacy_source      VARCHAR(40) NULL,             -- e.g. 'tb_admin', 'tb_student'
  legacy_id          BIGINT UNSIGNED NULL,
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_accounts_email (email),
  UNIQUE KEY uq_accounts_legacy (legacy_source, legacy_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE usr_account_roles (
  account_id  BIGINT UNSIGNED NOT NULL,
  role        ENUM('customer','contributor','admin','superadmin') NOT NULL,
  granted_by  BIGINT UNSIGNED NULL,
  granted_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  revoked_at  DATETIME NULL,
  PRIMARY KEY (account_id, role),
  CONSTRAINT fk_roles_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_roles_granted_by FOREIGN KEY (granted_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- One row per PIN issued. Only a keyed hash of the PIN is stored, never the PIN.
CREATE TABLE usr_login_pins (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id  BIGINT UNSIGNED NOT NULL,
  pin_hash    CHAR(64) NOT NULL,                   -- HMAC-SHA256 of the PIN
  attempts    TINYINT UNSIGNED NOT NULL DEFAULT 0,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at  DATETIME NOT NULL,
  used_at     DATETIME NULL,
  PRIMARY KEY (id),
  KEY ix_pins_account (account_id, created_at),
  CONSTRAINT fk_pins_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE log_login_attempts (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id       BIGINT UNSIGNED NULL,
  identifier_tried VARCHAR(255) NULL,
  outcome          ENUM('pin_sent','pin_ok','pin_wrong','pin_expired','pin_locked','unknown_account','not_admin','suspended','signed_out') NOT NULL,
  ip_hash          CHAR(64) NULL,                 -- salted hash, never the raw IP
  user_agent       VARCHAR(255) NULL,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_login_account (account_id, created_at),
  KEY ix_login_created (created_at),
  CONSTRAINT fk_login_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Gurus, artists and producers. Content credits point here (cnt_item_contributor).
CREATE TABLE usr_contributors (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contributor_type ENUM('guru','artist','producer') NOT NULL,
  display_name     VARCHAR(255) NOT NULL,
  status           ENUM('active','inactive') NOT NULL DEFAULT 'active',
  legacy_table     VARCHAR(40) NULL,
  legacy_id        BIGINT UNSIGNED NULL,
  created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_contributors_legacy (legacy_table, legacy_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Links a login account to a contributor record (a guru who can sign in).
CREATE TABLE usr_contributor_links (
  account_id     BIGINT UNSIGNED NOT NULL,
  contributor_id BIGINT UNSIGNED NOT NULL,
  verified_at    DATETIME NULL,
  PRIMARY KEY (account_id, contributor_id),
  KEY ix_links_contributor (contributor_id),
  CONSTRAINT fk_links_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_links_contributor FOREIGN KEY (contributor_id) REFERENCES usr_contributors (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Audit trail for admin actions: role changes, content edits and publishing.
CREATE TABLE log_admin_actions (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  actor_id     BIGINT UNSIGNED NOT NULL,
  action       VARCHAR(80) NOT NULL,
  target_type  VARCHAR(40) NULL,
  target_id    VARCHAR(64) NULL,
  before_json  JSON NULL,
  after_json   JSON NULL,
  created_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_admin_actor (actor_id, created_at),
  KEY ix_admin_target (target_type, target_id),
  CONSTRAINT fk_admin_actor FOREIGN KEY (actor_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
