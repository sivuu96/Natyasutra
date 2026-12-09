-- 033_permission_gaps.sql: three actions that hand over an account or give something away become sensitive
-- (a policy must include them, and the admin confirms it's them by emailed code first). Decided 2026-12-10.
-- Target: MySQL 8.0+, InnoDB, utf8mb4. Must match PERMISSIONS in src/admin/app/perms.py (a test checks this).
-- Safe to re-run: INSERT IGNORE, and UPDATE by code.
--
--   customer.email      (new)  change a customer's email, or mark it verified by hand. Split from customer.update.
--   order.mark_paid     (new)  mark an order paid, or record an offline sale given free. Split from order.update.
--   entitlement.update         give, extend and take away access: now sensitive.
--
-- Every policy that has customer.update or order.update gets the new permission split from it, so no one with a
-- policy loses what they could do. An admin with no policy now has only the view permissions (perms.py).

INSERT IGNORE INTO usr_permissions (code, resource, action, is_sensitive, description) VALUES
  ('customer.email',  'customer', 'email',     1, 'Change a customer''s email, or mark it verified by hand'),
  ('order.mark_paid', 'order',    'mark_paid', 1, 'Mark an order paid, or record a sale given free');

UPDATE usr_permissions SET is_sensitive = 1 WHERE code = 'entitlement.update';

UPDATE usr_permissions SET description = 'Record paid offline sales, cancel orders, ship products'
 WHERE code = 'order.update';

UPDATE usr_permissions SET description = 'Create and change discounts and their codes' WHERE code = 'coupon.manage';

INSERT IGNORE INTO usr_policy_permissions (policy_id, permission_id)
SELECT pp.policy_id, split.id
FROM usr_policy_permissions pp
JOIN usr_permissions parent ON parent.id = pp.permission_id
JOIN usr_permissions split
  ON (parent.code = 'customer.update' AND split.code = 'customer.email')
  OR (parent.code = 'order.update' AND split.code = 'order.mark_paid');
