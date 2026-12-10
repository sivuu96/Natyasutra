-- Ninth review (2026-12-11): only dance classes can be in Latest, NatyaSutra's highlight (admin/app/latest.py).
-- Workshops, webinars, other sections' classes and music albums ticked "Show in Latest" are unticked.
DELETE l FROM cnt_latest l
  JOIN cnt_collection c ON c.item_id = l.item_id
  LEFT JOIN dim_class_area a ON a.id = c.area_id
  WHERE c.kind <> 'programme' OR c.format <> 'class' OR a.code IS NULL OR a.code <> 'dance';
DELETE FROM cnt_latest WHERE item_id NOT IN (SELECT item_id FROM cnt_collection);
