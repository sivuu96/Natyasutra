-- One review per person per class or item (review, 2026-12-12). The old site let people send the same
-- review again and again; app/community.py save_review replaces a person's review instead of adding one,
-- and this key refuses a second one that is not hidden. Reviews brought over from the old site
-- (legacy_id set) are left out, as some people have several; once their copies are hidden the key can
-- cover every review.

ALTER TABLE eng_rating_review
  ADD UNIQUE KEY uq_rating_one_per_person (
    (CASE WHEN deleted_at IS NULL AND legacy_id IS NULL THEN account_id END),
    (CASE WHEN deleted_at IS NULL AND legacy_id IS NULL THEN item_id END));
