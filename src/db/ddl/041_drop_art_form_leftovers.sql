-- Eighth review (2026-12-10).
-- An art form page's text is its description, its parts shown on the site one under another
-- (History, Style, Today). 040 added the old site's three art form boxes to the end of it, and none
-- belongs there: "Banner text" repeats the opening, "Mudra" is only the words "Mudras / Hand Gestures"
-- (the caption of the old mudra picture) and "Quote" is the site's own mission statement, the same on
-- every page. They are cut off (the old database keeps them); a page left with no text loses its
-- empty description. The old texts mark each part's title in bold on a line of its own; each becomes
-- a heading. db/catalogue_review.py runs this same file on a fresh load.

UPDATE cnt_content_section s
JOIN cnt_collection c ON c.item_id = s.item_id AND c.kind = 'category'
JOIN dim_section_type t ON t.id = s.section_type_id AND t.code = 'description'
SET s.html_text = LEFT(s.html_text, LEAST(
  IF(LOCATE('<h2>Banner text</h2>', s.html_text) = 0, 16777215, LOCATE('<h2>Banner text</h2>', s.html_text) - 1),
  IF(LOCATE('<h2>Mudra</h2>', s.html_text) = 0, 16777215, LOCATE('<h2>Mudra</h2>', s.html_text) - 1),
  IF(LOCATE('<h2>Quote</h2>', s.html_text) = 0, 16777215, LOCATE('<h2>Quote</h2>', s.html_text) - 1)))
WHERE s.html_text LIKE '%<h2>Banner text</h2>%' OR s.html_text LIKE '%<h2>Mudra</h2>%'
   OR s.html_text LIKE '%<h2>Quote</h2>%';

-- A bold title on a line of its own ("<br><br><b>History of Kathak</b><br>", or at the start of a
-- paragraph) becomes a heading. Bold words inside a sentence stay bold.
UPDATE cnt_content_section s
JOIN cnt_collection c ON c.item_id = s.item_id AND c.kind = 'category'
JOIN dim_section_type t ON t.id = s.section_type_id AND t.code = 'description'
SET s.html_text = REGEXP_REPLACE(s.html_text,
  '(?:(?:\\s|<br>)*<br>\\s*|(?<=<p>))<b>\\s*([^<]+?)\\s*</b>\\s*<br>(?:\\s|<br>)*', '</p><h2>$1</h2><p>')
WHERE s.html_text REGEXP '(<br>\\s*|<p>)<b>[^<]+</b>\\s*<br>';

-- Tidy what that leaves: line breaks at the end of a paragraph, and empty paragraphs.
UPDATE cnt_content_section s
JOIN cnt_collection c ON c.item_id = s.item_id AND c.kind = 'category'
JOIN dim_section_type t ON t.id = s.section_type_id AND t.code = 'description'
SET s.html_text = REGEXP_REPLACE(REGEXP_REPLACE(s.html_text, '(<br>|\\s)+</p>', '</p>'), '<p>(\\s|<br>)*</p>', '')
WHERE s.html_text REGEXP '(<br>|\\s)+</p>|<p>(\\s|<br>)*</p>';

DELETE s FROM cnt_content_section s
JOIN cnt_collection c ON c.item_id = s.item_id AND c.kind = 'category'
JOIN dim_section_type t ON t.id = s.section_type_id AND t.code = 'description'
WHERE TRIM(s.html_text) = '';
