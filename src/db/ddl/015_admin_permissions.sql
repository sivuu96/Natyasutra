-- 015_admin_permissions.sql: the permissions the full admin app checks, and the policies that use them.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
-- 006_access_seed.sql seeded 18 starter permissions. The admin now covers the whole catalogue, people,
-- sales, money, community, insights, the page composer and settings, so it checks 12 more.
-- The list must match PERMISSIONS in src/admin/app/perms.py (a test checks this).
-- Safe to re-run: INSERT IGNORE, and UPDATE by code.

-- The programme permissions now cover all catalogue content, not only classes.
UPDATE usr_permissions SET description = 'See classes, music, galleries, products, articles and media'
 WHERE code = 'programme.view';
UPDATE usr_permissions SET description = 'Edit catalogue content' WHERE code = 'programme.update';
UPDATE usr_permissions SET description = 'Make catalogue content live' WHERE code = 'programme.publish';
UPDATE usr_permissions SET description = 'Approve reviews and reply to feedback' WHERE code = 'feedback.respond';
UPDATE usr_permissions SET description = 'Reject or hide a review, close feedback' WHERE code = 'feedback.hide';

INSERT IGNORE INTO usr_permissions (code, resource, action, is_sensitive, description) VALUES
  ('contributor.update', 'contributor',  'update',  0, 'Add and edit gurus and artists'),
  ('customer.update',    'customer',     'update',  0, 'Edit customer details and account status'),
  ('bank_details.update','bank_details', 'update',  1, 'Add and change bank details'),
  ('order.update',       'order',        'update',  0, 'Record offline sales, mark orders paid, cancel orders, ship products'),
  ('entitlement.update', 'entitlement',  'update',  0, 'Give, extend and take away access'),
  ('coupon.manage',      'coupon',       'manage',  0, 'Create and change coupons'),
  ('payout.request',     'payout',       'request', 0, 'Request a payout'),
  ('revenue.manage',     'revenue',      'manage',  1, 'Change deduction heads and revenue split rules'),
  ('report.view',        'report',       'view',    0, 'See reports'),
  ('composer.manage',    'composer',     'manage',  0, 'Change page blocks and zones'),
  ('settings.manage',    'settings',     'manage',  0, 'Change reference lists'),
  ('audit.view',         'audit',        'view',    0, 'See the activity and sign-in logs');

-- Paying out a payout is part of approving it in the app, so 'Approve' wording is widened.
UPDATE usr_permissions SET description = 'Approve and pay a payout. Not your own' WHERE code = 'payout.approve';

INSERT IGNORE INTO usr_policy_permissions (policy_id, permission_id)
SELECT p.id, q.id
FROM (
  SELECT 'catalogue_manager' AS policy_code, 'contributor.update' AS perm_code
  UNION ALL SELECT 'catalogue_manager', 'report.view'
  UNION ALL SELECT 'catalogue_manager', 'composer.manage'
  UNION ALL SELECT 'catalogue_manager', 'settings.manage'
  UNION ALL SELECT 'content_editor', 'contributor.update'
  UNION ALL SELECT 'finance', 'payout.request'
  UNION ALL SELECT 'finance', 'revenue.manage'
  UNION ALL SELECT 'finance', 'report.view'
  UNION ALL SELECT 'finance', 'price.view'
  UNION ALL SELECT 'finance', 'purchase.view'
  UNION ALL SELECT 'finance', 'customer.view'
  UNION ALL SELECT 'finance', 'programme.view'
  UNION ALL SELECT 'finance', 'bank_details.reveal'
  UNION ALL SELECT 'finance', 'bank_details.update'
  UNION ALL SELECT 'support', 'customer.update'
  UNION ALL SELECT 'support', 'transaction.view'
  UNION ALL SELECT 'support', 'order.update'
  UNION ALL SELECT 'support', 'entitlement.update'
  UNION ALL SELECT 'support', 'programme.view'
  UNION ALL SELECT 'moderator', 'programme.view'
  UNION ALL SELECT 'moderator', 'customer.view'
) pairs
JOIN usr_policies p ON p.code = pairs.policy_code
JOIN usr_permissions q ON q.code = pairs.perm_code;
