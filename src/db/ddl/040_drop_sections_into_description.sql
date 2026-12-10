-- Seventh review (2026-12-10).
-- An item's text is one description, with headings in it. The old site's titled sections (a class's
-- "More about this class": INTRODUCTION, ABOUT THE COMPOSITION, Credits ...; an art form page's
-- Banner text, Mudra and Quote), loaded as section type 'extra', are added to the end of the item's
-- description, in their order: each title as a heading (a sub-heading where it was one), then its
-- text. The sections themselves then go. db/catalogue_review.py runs this same file on a fresh load,
-- where the sections arrive after the schema.

-- Long enough for every item's sections together (the longest is under 10,000 characters).
SET SESSION group_concat_max_len = 4194304;

-- An item with sections but no description gets an empty one to add them to.
INSERT INTO cnt_content_section (item_id, section_type_id, html_text, display_order)
SELECT DISTINCT s.item_id, d.id, '', 0
FROM cnt_content_section s
JOIN dim_section_type x ON x.id = s.section_type_id AND x.code = 'extra'
JOIN dim_section_type d ON d.code = 'description'
WHERE NOT EXISTS (
  SELECT 1 FROM cnt_content_section e WHERE e.item_id = s.item_id AND e.section_type_id = d.id
);

UPDATE cnt_content_section d
JOIN dim_section_type dt ON dt.id = d.section_type_id AND dt.code = 'description'
JOIN (
  SELECT s.item_id,
         GROUP_CONCAT(
           CONCAT(
             IF(TRIM(IFNULL(s.title, '')) = '', '',
                CONCAT(IF(s.heading_level = 2, '<h3>', '<h2>'),
                       REPLACE(REPLACE(REPLACE(TRIM(s.title), '&', '&amp;'), '<', '&lt;'), '>', '&gt;'),
                       IF(s.heading_level = 2, '</h3>', '</h2>'))),
             IFNULL(s.html_text, ''))
           ORDER BY s.display_order, s.id SEPARATOR '') AS more_text
  FROM cnt_content_section s
  JOIN dim_section_type x ON x.id = s.section_type_id AND x.code = 'extra'
  GROUP BY s.item_id
) m ON m.item_id = d.item_id
SET d.html_text = CONCAT(IFNULL(d.html_text, ''), m.more_text);

DELETE s FROM cnt_content_section s
JOIN dim_section_type x ON x.id = s.section_type_id AND x.code = 'extra';
