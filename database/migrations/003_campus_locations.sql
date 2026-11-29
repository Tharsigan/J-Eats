-- =============================================================
-- Migration 003: campus map locations in the database.
-- Creates `campus_locations` and fills it with the pins the frontend used to
-- hardcode (lib/mock-data/campus.ts MAP_POINTS and CampusRoute's extra pins).
-- Only adds a table and rows; changes nothing that already exists.
--
-- x / y are positions on the schematic campus map (0-100), not GPS.
-- aliases: comma-separated words that map a free-text place name (an order's
--   destination or a vendor name) to this pin; pins are checked in
--   match_priority order (lowest first).
-- sort_order: the order pins are listed in on the map.
-- show_on_map: listed on the customer Campus map page. The other pins are used
--   for delivery routes and destination suggestions only, as before.
-- =============================================================

CREATE TABLE IF NOT EXISTS campus_locations (
  id          VARCHAR(40)  NOT NULL PRIMARY KEY,
  name        VARCHAR(120) NOT NULL,
  kind        ENUM('cafeteria', 'pickup') NOT NULL,
  x           DECIMAL(5,2) NOT NULL,
  y           DECIMAL(5,2) NOT NULL,
  vendor_id   VARCHAR(40)  NULL,
  aliases     VARCHAR(255) NULL,
  show_on_map BOOLEAN      NOT NULL DEFAULT TRUE,
  sort_order  INT          NOT NULL DEFAULT 0,
  match_priority INT       NOT NULL DEFAULT 0,
  active      BOOLEAN      NOT NULL DEFAULT TRUE,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_campus_locations_vendor FOREIGN KEY (vendor_id) REFERENCES vendors (id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  KEY idx_campus_locations_active (active, sort_order)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO campus_locations (id, name, kind, x, y, aliases, show_on_map, sort_order, match_priority) VALUES
  ('p1', 'Central Canteen',       'cafeteria', 38, 42, NULL,                   TRUE,  10, 90),
  ('p2', 'Faculty Café',          'cafeteria', 68, 28, 'café,cafe',            TRUE,  20, 40),
  ('p3', 'Gate 2 pickup',         'pickup',    22, 70, 'gate',                 TRUE,  30, 20),
  ('p4', 'Library steps',         'pickup',    58, 62, 'library',              TRUE,  40, 10),
  ('p5', 'Hostel Block C',        'pickup',    82, 78, 'hostel',               TRUE,  50, 30),
  ('g2', 'Gate 2 · Faculty entrance', 'pickup', 22, 70, NULL,            FALSE, 31, 21),
  ('lp', 'Library pickup zone',   'pickup',    58, 62, NULL,                   FALSE, 41, 11),
  ('fm', 'Faculty of Management', 'pickup',    30, 24, 'management',           FALSE, 60, 50),
  ('bl', 'The Burger Lab',        'cafeteria', 52, 22, 'burger',               FALSE, 70, 60),
  ('ss', 'Slice Society',         'cafeteria', 74, 50, 'slice,student centre', FALSE, 80, 70),
  ('gb', 'Green Bowl Café',       'cafeteria', 20, 48, 'green,arts',           FALSE, 90, 80);

-- Link cafeteria pins to their vendor rows when those vendors exist.
UPDATE campus_locations cl JOIN vendors v ON v.id = 'v_cc' SET cl.vendor_id = v.id WHERE cl.id = 'p1' AND cl.vendor_id IS NULL;
UPDATE campus_locations cl JOIN vendors v ON v.id = 'v_fc' SET cl.vendor_id = v.id WHERE cl.id = 'p2' AND cl.vendor_id IS NULL;
UPDATE campus_locations cl JOIN vendors v ON v.id = 'v_bl' SET cl.vendor_id = v.id WHERE cl.id = 'bl' AND cl.vendor_id IS NULL;
UPDATE campus_locations cl JOIN vendors v ON v.id = 'v_ss' SET cl.vendor_id = v.id WHERE cl.id = 'ss' AND cl.vendor_id IS NULL;
UPDATE campus_locations cl JOIN vendors v ON v.id = 'v_gb' SET cl.vendor_id = v.id WHERE cl.id = 'gb' AND cl.vendor_id IS NULL;
