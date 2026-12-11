-- Accounts and access. Sign-in accounts, one-time codes, roles, permissions, policies, settings and the logs of sign-ins and admin actions.
-- Part of the baseline schema written by db/tools/make_baseline.py on 2026-12-11. A note marked (NNN_name.sql) is from that older file, in git under the tag
-- before-squash.

-- Columns:
--   legacy_source: e.g. 'tb_admin', 'tb_student'
CREATE TABLE usr_accounts (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  email varchar(255) NOT NULL,
  phone varchar(20) DEFAULT NULL,
  status enum('pending','active','suspended','closed') NOT NULL DEFAULT 'pending',
  email_verified_at datetime DEFAULT NULL,
  last_login_at datetime DEFAULT NULL,
  legacy_source varchar(40) DEFAULT NULL,
  legacy_id bigint unsigned DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_accounts_email (email),
  UNIQUE KEY uq_accounts_legacy (legacy_source,legacy_id),
  KEY ix_accounts_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE cfg_setting (
  code varchar(60) NOT NULL,
  int_value int DEFAULT NULL,
  updated_by bigint unsigned DEFAULT NULL,
  updated_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (code),
  KEY fk_setting_updated_by (updated_by),
  CONSTRAINT fk_setting_updated_by FOREIGN KEY (updated_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Audit trail for admin actions: role changes, content edits and publishing.
CREATE TABLE log_admin_actions (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  actor_id bigint unsigned NOT NULL,
  action varchar(80) NOT NULL,
  target_type varchar(40) DEFAULT NULL,
  target_id varchar(64) DEFAULT NULL,
  before_json json DEFAULT NULL,
  after_json json DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_admin_actor (actor_id,created_at),
  KEY ix_admin_target (target_type,target_id),
  KEY ix_admin_created (created_at),
  CONSTRAINT fk_admin_actor FOREIGN KEY (actor_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   ip_hash: salted hash, never the raw IP
CREATE TABLE log_login_attempts (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  account_id bigint unsigned DEFAULT NULL,
  identifier_tried varchar(255) DEFAULT NULL,
  outcome enum('pin_sent','pin_ok','pin_wrong','pin_expired','pin_locked','unknown_account','not_admin','suspended','signed_out') NOT NULL,
  ip_hash char(64) DEFAULT NULL,
  user_agent varchar(255) DEFAULT NULL,
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY ix_login_account (account_id,created_at),
  KEY ix_login_created (created_at),
  CONSTRAINT fk_login_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE usr_account_roles (
  account_id bigint unsigned NOT NULL,
  role enum('customer','contributor','admin','superadmin') NOT NULL,
  granted_by bigint unsigned DEFAULT NULL,
  granted_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  revoked_at datetime DEFAULT NULL,
  PRIMARY KEY (account_id,role),
  KEY fk_roles_granted_by (granted_by),
  CONSTRAINT fk_roles_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_roles_granted_by FOREIGN KEY (granted_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   ended_by: the admin who signed it out
CREATE TABLE usr_customer_session (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  account_id bigint unsigned NOT NULL,
  token_hash char(64) NOT NULL,
  user_agent varchar(255) DEFAULT NULL,
  ip varchar(45) DEFAULT NULL,
  started_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_seen_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  ended_at datetime DEFAULT NULL,
  end_reason enum('signed_out','newer_sign_in','staff','expired') DEFAULT NULL,
  ended_by bigint unsigned DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_customer_session_token (token_hash),
  KEY ix_customer_session_account (account_id,ended_at),
  KEY fk_customer_session_ended_by (ended_by),
  CONSTRAINT fk_customer_session_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_customer_session_ended_by FOREIGN KEY (ended_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- One row per PIN issued. Only a keyed hash of the PIN is stored, never the PIN.
-- Columns:
--   pin_hash: HMAC-SHA256 of the PIN
CREATE TABLE usr_login_pins (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  account_id bigint unsigned NOT NULL,
  pin_hash char(64) NOT NULL,
  attempts tinyint unsigned NOT NULL DEFAULT '0',
  created_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at datetime NOT NULL,
  used_at datetime DEFAULT NULL,
  PRIMARY KEY (id),
  KEY ix_pins_account (account_id,created_at),
  CONSTRAINT fk_pins_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Permissions are defined in code and seeded (006_access_seed.sql). Admins cannot add new ones.
-- Columns:
--   code: for example payout.approve
--   is_sensitive: requires fresh step-up 2FA
CREATE TABLE usr_permissions (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(80) NOT NULL,
  resource varchar(40) NOT NULL,
  action varchar(30) NOT NULL,
  is_sensitive tinyint(1) NOT NULL DEFAULT '0',
  description varchar(255) DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_permissions_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Columns:
--   actor_role: who may hold it. Superadmin is a role, not a policy.
--   max_scope: contributor policies are 'filtered' only
CREATE TABLE usr_policies (
  id smallint unsigned NOT NULL AUTO_INCREMENT,
  code varchar(60) NOT NULL,
  name varchar(120) NOT NULL,
  actor_role enum('admin','contributor') NOT NULL,
  max_scope enum('all','filtered') NOT NULL,
  is_system tinyint(1) NOT NULL DEFAULT '1',
  description varchar(500) DEFAULT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_policies_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- An assignment gives a policy to an account. Revoking sets revoked_at; rows are not deleted.
CREATE TABLE usr_policy_assignments (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  account_id bigint unsigned NOT NULL,
  policy_id smallint unsigned NOT NULL,
  scope enum('all','filtered') NOT NULL DEFAULT 'filtered',
  granted_by bigint unsigned NOT NULL,
  granted_at datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at datetime DEFAULT NULL,
  revoked_at datetime DEFAULT NULL,
  revoked_by bigint unsigned DEFAULT NULL,
  reason varchar(255) DEFAULT NULL,
  PRIMARY KEY (id),
  KEY ix_assign_account (account_id,revoked_at,expires_at),
  KEY ix_assign_policy (policy_id),
  KEY fk_assign_granted_by (granted_by),
  KEY fk_assign_revoked_by (revoked_by),
  CONSTRAINT fk_assign_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_assign_granted_by FOREIGN KEY (granted_by) REFERENCES usr_accounts (id),
  CONSTRAINT fk_assign_policy FOREIGN KEY (policy_id) REFERENCES usr_policies (id),
  CONSTRAINT fk_assign_revoked_by FOREIGN KEY (revoked_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Row filters for a 'filtered' assignment, for example payout.amount <= 50000.
-- field_code must exist in the code registry; no SQL is built from input.
-- Columns:
--   field_code: for example payout.payee_guru_id
--   value_json: literal values, or {"ref": "$self.guru_ids"}
CREATE TABLE usr_policy_assignment_filters (
  id bigint unsigned NOT NULL AUTO_INCREMENT,
  assignment_id bigint unsigned NOT NULL,
  field_code varchar(80) NOT NULL,
  operator enum('eq','in','lte','gte','between') NOT NULL,
  value_json json DEFAULT NULL,
  PRIMARY KEY (id),
  KEY ix_filters_assignment (assignment_id),
  CONSTRAINT fk_filters_assignment FOREIGN KEY (assignment_id) REFERENCES usr_policy_assignments (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE usr_policy_permissions (
  policy_id smallint unsigned NOT NULL,
  permission_id smallint unsigned NOT NULL,
  PRIMARY KEY (policy_id,permission_id),
  KEY ix_pp_permission (permission_id),
  CONSTRAINT fk_pp_permission FOREIGN KEY (permission_id) REFERENCES usr_permissions (id),
  CONSTRAINT fk_pp_policy FOREIGN KEY (policy_id) REFERENCES usr_policies (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
