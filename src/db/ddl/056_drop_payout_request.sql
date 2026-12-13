-- With no request step (055), "Request a payout" goes: taken out of the policies that had it, then removed.
DELETE FROM usr_policy_permissions WHERE permission_id = (SELECT id FROM (SELECT id FROM usr_permissions WHERE code = 'payout.request') AS p);
DELETE FROM usr_permissions WHERE code = 'payout.request';
