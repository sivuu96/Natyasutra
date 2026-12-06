-- 019_music_section_off.sql: hide the Music classes section until music classes are offered.
-- Target: MySQL 8.0+, InnoDB, utf8mb4.
-- The business asked for this on 2026-12-06: there are no music classes yet. The section stays, so the
-- one draft music class and the Ghazal workshop keep it, and a superadmin turns it back on in
-- Settings > Lists > Class sections ("Can be chosen") when music classes start.

UPDATE dim_class_area SET is_active = 0 WHERE code = 'music';
