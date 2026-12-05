-- 005_access_control.sql: phase 2. Permissions, policies and how they are assigned.
-- Target: MySQL 8.0+, InnoDB, utf8mb4. Source: studio/docs/auth-rbac.md, section 7.
--
-- Roles stay in usr_account_roles (001_auth.sql). Policies are bundles of permissions given
-- to admins and contributors. The admin app keeps checking roles until the policy screens
-- are built, so these tables can be filled before anything reads them.

-- Permissions are defined in code and seeded (006_access_seed.sql). Admins cannot add new ones.
CREATE TABLE usr_permissions (
  id           SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code         VARCHAR(80) NOT NULL,                -- for example payout.approve
  resource     VARCHAR(40) NOT NULL,
  action       VARCHAR(30) NOT NULL,
  is_sensitive TINYINT(1) NOT NULL DEFAULT 0,       -- requires fresh step-up 2FA
  description  VARCHAR(255) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_permissions_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE usr_policies (
  id          SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
  code        VARCHAR(60) NOT NULL,
  name        VARCHAR(120) NOT NULL,
  actor_role  ENUM('admin','contributor') NOT NULL, -- who may hold it. Superadmin is a role, not a policy.
  max_scope   ENUM('all','filtered') NOT NULL,      -- contributor policies are 'filtered' only
  is_system   TINYINT(1) NOT NULL DEFAULT 1,
  description VARCHAR(500) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_policies_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE usr_policy_permissions (
  policy_id     SMALLINT UNSIGNED NOT NULL,
  permission_id SMALLINT UNSIGNED NOT NULL,
  PRIMARY KEY (policy_id, permission_id),
  KEY ix_pp_permission (permission_id),
  CONSTRAINT fk_pp_policy FOREIGN KEY (policy_id) REFERENCES usr_policies (id),
  CONSTRAINT fk_pp_permission FOREIGN KEY (permission_id) REFERENCES usr_permissions (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- An assignment gives a policy to an account. Revoking sets revoked_at; rows are not deleted.
CREATE TABLE usr_policy_assignments (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  account_id   BIGINT UNSIGNED NOT NULL,
  policy_id    SMALLINT UNSIGNED NOT NULL,
  scope        ENUM('all','filtered') NOT NULL DEFAULT 'filtered',
  granted_by   BIGINT UNSIGNED NOT NULL,
  granted_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at   DATETIME NULL,
  revoked_at   DATETIME NULL,
  revoked_by   BIGINT UNSIGNED NULL,
  reason       VARCHAR(255) NULL,
  PRIMARY KEY (id),
  KEY ix_assign_account (account_id, revoked_at, expires_at),
  KEY ix_assign_policy (policy_id),
  CONSTRAINT fk_assign_account FOREIGN KEY (account_id) REFERENCES usr_accounts (id),
  CONSTRAINT fk_assign_policy FOREIGN KEY (policy_id) REFERENCES usr_policies (id),
  CONSTRAINT fk_assign_granted_by FOREIGN KEY (granted_by) REFERENCES usr_accounts (id),
  CONSTRAINT fk_assign_revoked_by FOREIGN KEY (revoked_by) REFERENCES usr_accounts (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Row filters for a 'filtered' assignment, for example payout.amount <= 50000.
-- field_code must exist in the code registry; no SQL is built from input.
CREATE TABLE usr_policy_assignment_filters (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  assignment_id  BIGINT UNSIGNED NOT NULL,
  field_code     VARCHAR(80) NOT NULL,              -- for example payout.payee_guru_id
  operator       ENUM('eq','in','lte','gte','between') NOT NULL,
  value_json     JSON NULL,                         -- literal values, or {"ref": "$self.guru_ids"}
  PRIMARY KEY (id),
  KEY ix_filters_assignment (assignment_id),
  CONSTRAINT fk_filters_assignment FOREIGN KEY (assignment_id) REFERENCES usr_policy_assignments (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
