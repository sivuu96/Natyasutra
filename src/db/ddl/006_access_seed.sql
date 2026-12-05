-- 006_access_seed.sql: starter permissions and the six first-cut policies.
-- Source: studio/docs/auth-rbac.md, section 8. This is a proposal: the business should review
-- the lists before any policy is assigned. Re-running is safe (INSERT IGNORE).

INSERT IGNORE INTO usr_permissions (code, resource, action, is_sensitive, description) VALUES
  ('programme.view',         'programme',    'view',    0, 'See classes and their videos'),
  ('programme.update',       'programme',    'update',  0, 'Edit a class'),
  ('programme.publish',      'programme',    'publish', 0, 'Make a class live'),
  ('price.view',             'price',        'view',    0, 'See prices'),
  ('price.update',           'price',        'update',  1, 'Change prices'),
  ('payout.view',            'payout',       'view',    0, 'See payouts'),
  ('payout.approve',         'payout',       'approve', 1, 'Approve a payout. Not your own'),
  ('refund.create',          'refund',       'create',  1, 'Create a refund'),
  ('transaction.view',       'transaction',  'view',    0, 'See transactions and orders'),
  ('report.export',          'report',       'export',  0, 'Export reports'),
  ('bank_details.reveal',    'bank_details', 'reveal',  1, 'See a full bank account number'),
  ('customer.view',          'customer',     'view',    0, 'See customer accounts'),
  ('purchase.view',          'purchase',     'view',    0, 'See what a customer bought'),
  ('password_reset.initiate','password_reset','initiate',1,'Start a password reset for a customer'),
  ('feedback.view',          'feedback',     'view',    0, 'Read reviews and feedback'),
  ('feedback.respond',       'feedback',     'respond', 0, 'Reply to a review or feedback'),
  ('feedback.hide',          'feedback',     'hide',    0, 'Hide a review from the site'),
  ('policy.manage',          'policy',       'manage',  1, 'Grant and revoke policies. Superadmin by default');

INSERT IGNORE INTO usr_policies (code, name, actor_role, max_scope, is_system, description) VALUES
  ('catalogue_manager', 'Catalogue manager', 'admin',       'all',      1,
     'Classes, videos and prices. No payouts or refunds.'),
  ('content_editor',    'Content editor',    'admin',       'all',      1,
     'Edit class and article content. No pricing or money.'),
  ('finance',           'Finance',           'admin',       'filtered', 1,
     'Payouts, refunds, transactions and reports. No catalogue edits or account deletion.'),
  ('support',           'Support',           'admin',       'filtered', 1,
     'Look up customers and purchases, and start password resets. No bank details or refunds.'),
  ('moderator',         'Moderator',         'admin',       'all',      1,
     'Reviews and feedback: read, reply and hide. No pricing or money.'),
  ('contributor_own',   'Contributor (own work)', 'contributor', 'filtered', 1,
     'Own classes and their videos, replies to own feedback, own earnings. No other contributor data.');

INSERT IGNORE INTO usr_policy_permissions (policy_id, permission_id)
SELECT p.id, q.id
FROM (
  SELECT 'catalogue_manager' AS policy_code, 'programme.view' AS perm_code
  UNION ALL SELECT 'catalogue_manager', 'programme.update'
  UNION ALL SELECT 'catalogue_manager', 'programme.publish'
  UNION ALL SELECT 'catalogue_manager', 'price.view'
  UNION ALL SELECT 'catalogue_manager', 'price.update'
  UNION ALL SELECT 'content_editor', 'programme.view'
  UNION ALL SELECT 'content_editor', 'programme.update'
  UNION ALL SELECT 'finance', 'payout.view'
  UNION ALL SELECT 'finance', 'payout.approve'
  UNION ALL SELECT 'finance', 'refund.create'
  UNION ALL SELECT 'finance', 'transaction.view'
  UNION ALL SELECT 'finance', 'report.export'
  UNION ALL SELECT 'support', 'customer.view'
  UNION ALL SELECT 'support', 'purchase.view'
  UNION ALL SELECT 'support', 'password_reset.initiate'
  UNION ALL SELECT 'moderator', 'feedback.view'
  UNION ALL SELECT 'moderator', 'feedback.respond'
  UNION ALL SELECT 'moderator', 'feedback.hide'
  UNION ALL SELECT 'contributor_own', 'programme.view'
  UNION ALL SELECT 'contributor_own', 'programme.update'
  UNION ALL SELECT 'contributor_own', 'feedback.respond'
  UNION ALL SELECT 'contributor_own', 'payout.view'
) pairs
JOIN usr_policies p ON p.code = pairs.policy_code
JOIN usr_permissions q ON q.code = pairs.perm_code;
