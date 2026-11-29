-- Migration 002 (was 001_optional_demo_tags.sql): give the seeded demo menu
-- items their card labels. Only touches those 9 demo rows, and only where
-- `tag` is still empty, so it never overwrites a label you set yourself.
UPDATE menu_items SET tag = 'Campus favourite', featured = TRUE WHERE id = 'm_rice_curry' AND tag IS NULL;
UPDATE menu_items SET tag = 'Student pick', featured = TRUE WHERE id = 'm_kottu' AND tag IS NULL;
UPDATE menu_items SET tag = 'Quick bite' WHERE id IN ('m_rolls', 'm_wrap') AND tag IS NULL;
UPDATE menu_items SET tag = 'Cool down' WHERE id = 'm_choco' AND tag IS NULL;
UPDATE menu_items SET tag = 'Sold out soon' WHERE id = 'm_stringhop' AND tag IS NULL;
UPDATE menu_items SET tag = 'Student bite' WHERE id = 'm_burger' AND tag IS NULL;
UPDATE menu_items SET tag = 'Vegetarian' WHERE id IN ('m_pizza', 'm_garden') AND tag IS NULL;
