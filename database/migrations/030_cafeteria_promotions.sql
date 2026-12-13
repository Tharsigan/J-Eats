-- =============================================================
-- Migration 030: cafeteria promotions (routes/promotions.py)
--
-- Two separate systems with separate tables and rules:
--
-- explore_ads            System A. A cafeteria asks for a promotional
--                        card in Customer > Explore Foods. An admin must
--                        approve it; it then shows for 24 hours from the
--                        approved start. Asked at least 24 hours ahead;
--                        at most one request per cafeteria per campus day
--                        (UNIQUE vendor_id + request_day). Pending,
--                        rejected and withdrawn requests never show.
-- vendor_featured_items  System B. Up to 3 of a cafeteria's own menu items
--                        shown at the top of its page (positions 1-3), no
--                        approval. An item that is unavailable or sold out
--                        is hidden automatically; deleting a menu item
--                        removes it here. Optional own 4:3 photo.
--
-- Only creates tables. No existing table or value changes.
-- =============================================================

CREATE TABLE IF NOT EXISTS explore_ads (
  id               VARCHAR(36)   NOT NULL PRIMARY KEY,
  seq              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  vendor_id        VARCHAR(36)   NOT NULL,
  title            VARCHAR(80)   NOT NULL,
  description      VARCHAR(200)  NOT NULL,
  image_path       VARCHAR(80)   NOT NULL,
  requested_start  DATETIME      NOT NULL,          -- UTC
  request_day      DATE          NOT NULL,          -- the campus day the request was sent
  status           ENUM('pending','approved','rejected','withdrawn') NOT NULL DEFAULT 'pending',
  approved_start   DATETIME      NULL,              -- UTC
  approved_end     DATETIME      NULL,              -- approved_start + 24 hours
  reject_reason    VARCHAR(255)  NULL,
  created_by       VARCHAR(36)   NOT NULL,
  reviewed_by      VARCHAR(36)   NULL,
  reviewed_at      DATETIME      NULL,
  created_at       DATETIME      NOT NULL,
  UNIQUE KEY uq_explore_ads_seq (seq),
  UNIQUE KEY uq_explore_ads_vendor_day (vendor_id, request_day),
  KEY idx_explore_ads_live (status, approved_start, approved_end),
  KEY idx_explore_ads_vendor (vendor_id, created_at),
  CONSTRAINT fk_explore_ads_vendor FOREIGN KEY (vendor_id) REFERENCES vendors (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_explore_ads_creator FOREIGN KEY (created_by) REFERENCES users (id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_explore_ads_reviewer FOREIGN KEY (reviewed_by) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS vendor_featured_items (
  vendor_id   VARCHAR(36)  NOT NULL,
  position    TINYINT      NOT NULL,
  item_id     VARCHAR(36)  NOT NULL,
  image_path  VARCHAR(80)  NULL,
  created_at  DATETIME     NOT NULL,
  PRIMARY KEY (vendor_id, position),
  UNIQUE KEY uq_featured_item (vendor_id, item_id),
  KEY idx_featured_item (item_id),
  CONSTRAINT chk_featured_position CHECK (position BETWEEN 1 AND 3),
  CONSTRAINT fk_featured_vendor FOREIGN KEY (vendor_id) REFERENCES vendors (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_featured_item FOREIGN KEY (item_id) REFERENCES menu_items (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB;
