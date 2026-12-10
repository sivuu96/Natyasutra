-- Sixth review (2026-12-10).
-- A class has two categories: its art form and its programme. "Art form" is the dance section's word
-- for it everywhere (it was "Dance form").
UPDATE dim_class_area SET category_label = 'Art form' WHERE code = 'dance' AND category_label = 'Dance form';

-- The old site's extra categories on classes (its "related category" and theme, such as Health or the
-- workshop kinds already recorded as format and how people attend) are not used: the links go, the
-- categories themselves stay.
DELETE ic FROM cnt_item_category ic
JOIN cnt_collection c ON c.item_id = ic.item_id AND c.kind = 'programme'
WHERE ic.is_primary = 0;

-- Deleted track uploads are not in their album. The album brought back for its buyers
-- (Thiruvathirappattukal, old album 43) came with 156 deleted re-uploads of its 11 tracks.
DELETE ms FROM cnt_membership ms
JOIN cnt_collection c ON c.item_id = ms.collection_item_id AND c.kind = 'album'
JOIN cnt_item t ON t.id = ms.item_id
WHERE t.deleted_at IS NOT NULL;
