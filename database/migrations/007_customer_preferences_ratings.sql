-- =============================================================
-- Migration 007: customer features (roadmap Phase 4).
--
-- dietary_tags          the dietary labels a meal can carry and a customer
--                       can ask for: vegetarian, vegan, halal, no beef,
--                       no pork, nut free, dairy free, gluten free, egg free.
-- menu_item_tags        which labels a menu item meets (set by its cafeteria).
--                       The 9 demo items get labels from their descriptions.
-- customer_preferences  the labels a customer wants. Checkout warns when a
--                       meal does not meet one of them; /menu?diet= filters.
-- saved_addresses       a customer's saved delivery places (a campus map pin
--                       and/or free text, an optional note, one default).
-- service_ratings       one rating per order: delivery (rider) and
--                       cleanliness (cafeteria), with an optional comment.
-- reviews               a meal can be reviewed once per order
--                       (unique order_id + item_id). Any old duplicates
--                       keep their text but lose the order link first.
-- stalls.active / ends_on / created_at / updated_at
--                       admins open, close and edit fundraising stalls.
--
-- Only adds tables, columns and rows, except unlinking duplicate reviews.
-- Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS dietary_tags (
  id          VARCHAR(30)  NOT NULL PRIMARY KEY,
  label       VARCHAR(60)  NOT NULL,
  description VARCHAR(255) NULL,
  sort_order  INT          NOT NULL DEFAULT 0
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO dietary_tags (id, label, description, sort_order) VALUES
  ('vegetarian',  'Vegetarian',  'No meat or fish.',                          10),
  ('vegan',       'Vegan',       'No meat, fish, egg, dairy or honey.',       20),
  ('halal',       'Halal',       'Prepared to halal requirements.',           30),
  ('no_beef',     'No beef',     'Contains no beef.',                         40),
  ('no_pork',     'No pork',     'Contains no pork.',                         50),
  ('nut_free',    'Nut free',    'No nuts and no known traces of nuts.',      60),
  ('dairy_free',  'Dairy free',  'No milk, cheese, butter or cream.',         70),
  ('gluten_free', 'Gluten free', 'No wheat, barley or rye.',                  80),
  ('egg_free',    'Egg free',    'Contains no egg.',                          90);

CREATE TABLE IF NOT EXISTS menu_item_tags (
  item_id  VARCHAR(36) NOT NULL,
  tag_id   VARCHAR(30) NOT NULL,
  PRIMARY KEY (item_id, tag_id),
  KEY idx_menu_item_tags_tag (tag_id),
  CONSTRAINT fk_item_tags_item FOREIGN KEY (item_id) REFERENCES menu_items (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_item_tags_tag FOREIGN KEY (tag_id) REFERENCES dietary_tags (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Demo labels, only for the seeded items that exist.
INSERT IGNORE INTO menu_item_tags (item_id, tag_id)
SELECT m.id, t.id FROM menu_items m JOIN dietary_tags t
  ON (m.id, t.id) IN (
    ('m_rice_curry', 'no_beef'), ('m_rice_curry', 'no_pork'), ('m_rice_curry', 'nut_free'), ('m_rice_curry', 'egg_free'),
    ('m_kottu', 'no_beef'), ('m_kottu', 'no_pork'), ('m_kottu', 'nut_free'),
    ('m_rolls', 'no_beef'), ('m_rolls', 'no_pork'), ('m_rolls', 'nut_free'), ('m_rolls', 'dairy_free'),
    ('m_choco', 'vegetarian'), ('m_choco', 'no_beef'), ('m_choco', 'no_pork'), ('m_choco', 'nut_free'),
    ('m_choco', 'gluten_free'), ('m_choco', 'egg_free'),
    ('m_stringhop', 'vegetarian'), ('m_stringhop', 'no_beef'), ('m_stringhop', 'no_pork'), ('m_stringhop', 'nut_free'),
    ('m_stringhop', 'dairy_free'),
    ('m_burger', 'no_beef'), ('m_burger', 'no_pork'), ('m_burger', 'nut_free'),
    ('m_pizza', 'vegetarian'), ('m_pizza', 'no_beef'), ('m_pizza', 'no_pork'), ('m_pizza', 'nut_free'), ('m_pizza', 'egg_free'),
    ('m_garden', 'vegetarian'), ('m_garden', 'vegan'), ('m_garden', 'no_beef'), ('m_garden', 'no_pork'),
    ('m_garden', 'dairy_free'), ('m_garden', 'gluten_free'), ('m_garden', 'egg_free'),
    ('m_wrap', 'no_beef'), ('m_wrap', 'no_pork'), ('m_wrap', 'nut_free')
  );

CREATE TABLE IF NOT EXISTS customer_preferences (
  user_id     VARCHAR(36) NOT NULL,
  tag_id      VARCHAR(30) NOT NULL,
  created_at  DATETIME    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, tag_id),
  CONSTRAINT fk_preferences_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_preferences_tag FOREIGN KEY (tag_id) REFERENCES dietary_tags (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS saved_addresses (
  id                  VARCHAR(36)  NOT NULL PRIMARY KEY,
  user_id             VARCHAR(36)  NOT NULL,
  label               VARCHAR(60)  NOT NULL,             -- "Hostel", "Lab"
  campus_location_id  VARCHAR(40)  NULL,                 -- a campus map pin, if one fits
  destination         VARCHAR(160) NOT NULL,             -- what the rider sees
  note                VARCHAR(255) NULL,                 -- "Room 214, ring twice"
  is_default          BOOLEAN      NOT NULL DEFAULT FALSE,
  created_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_saved_addresses_user (user_id, is_default),
  CONSTRAINT fk_addresses_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_addresses_location FOREIGN KEY (campus_location_id) REFERENCES campus_locations (id)
    ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS service_ratings (
  id                  VARCHAR(36)  NOT NULL PRIMARY KEY,
  order_id            VARCHAR(12)  NOT NULL,
  customer_id         VARCHAR(36)  NULL,
  vendor_id           VARCHAR(36)  NOT NULL,
  courier_id          VARCHAR(36)  NULL,                 -- the rider, for delivery orders
  delivery_rating     TINYINT      NULL,                 -- 1-5, delivery orders only
  cleanliness_rating  TINYINT      NULL,                 -- 1-5, the cafeteria
  comment             TEXT         NULL,
  created_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_service_ratings_order (order_id),
  KEY idx_service_ratings_vendor (vendor_id, created_at),
  KEY idx_service_ratings_courier (courier_id, created_at),
  CONSTRAINT fk_service_ratings_order FOREIGN KEY (order_id) REFERENCES orders (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_service_ratings_customer FOREIGN KEY (customer_id) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_service_ratings_vendor FOREIGN KEY (vendor_id) REFERENCES vendors (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_service_ratings_courier FOREIGN KEY (courier_id) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_service_delivery CHECK (delivery_rating IS NULL OR delivery_rating BETWEEN 1 AND 5),
  CONSTRAINT chk_service_cleanliness CHECK (cleanliness_rating IS NULL OR cleanliness_rating BETWEEN 1 AND 5)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- One review per meal per order. Older duplicates keep their text and stars
-- but are unlinked from the order (the earliest one keeps the link).
UPDATE reviews r
  JOIN reviews k ON k.order_id = r.order_id AND k.item_id = r.item_id
               AND (k.created_at < r.created_at OR (k.created_at = r.created_at AND k.id < r.id))
   SET r.order_id = NULL
 WHERE r.order_id IS NOT NULL;

ALTER TABLE reviews
  ADD UNIQUE KEY IF NOT EXISTS uq_reviews_order_item (order_id, item_id);

ALTER TABLE stalls
  ADD COLUMN IF NOT EXISTS active BOOLEAN NOT NULL DEFAULT TRUE AFTER goal,
  ADD COLUMN IF NOT EXISTS ends_on DATE NULL AFTER active,
  ADD COLUMN IF NOT EXISTS created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP AFTER ends_on,
  ADD COLUMN IF NOT EXISTS updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP AFTER created_at;

ALTER TABLE stalls
  ADD CONSTRAINT IF NOT EXISTS chk_stalls_goal CHECK (goal > 0);
