-- Payments to gurus and artists are recorded, not requested and approved (review, 2026-12-13: "we don't
-- request, we pay"). A payment is recorded once it is made, with the day it was paid, which can be in the
-- past (the 2024 and 2025 payments were never logged on the old site). So a paid payout no longer needs an
-- approver. requested_by is who recorded it; approved_by and approved_at stay empty from now on.
ALTER TABLE rev_payout
  DROP CHECK ck_payout_paid_needs_approval,
  DROP CHECK ck_payout_separate_approver;

-- Recording a payment needs payout.approve, which Finance has.
UPDATE usr_permissions SET description = 'Record payments to gurus and artists' WHERE code = 'payout.approve';
