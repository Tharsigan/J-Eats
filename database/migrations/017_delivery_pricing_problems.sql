-- =============================================================
-- Migration 017: admin-editable delivery fee rates, pricing history,
-- the fee breakdown on each order, and riders' delivery-problem reports
-- (owner's plan, revision 4, 11 Dec 2026).
--
-- delivery_fee_rates      one row per customer category with its normal
--                         and rainy fee. Starts at today's values:
--                         student 20/30, academic 50/60, non-academic 10/30.
-- pricing_changes         every change to a rate or to the rain switch:
--                         who, when, the old and the new value. Append-only.
-- orders.fee_category,    the fee's parts, saved at checkout and never
-- fee_weather, fee_normal, recalculated: delivery_fee (unchanged meaning)
-- fee_rain_surcharge      = fee_normal + fee_rain_surcharge. Older orders
--                         keep NULL parts.
-- delivery_problems       a rider's report that a delivery can't be
--                         completed. Moves no money: an admin answers it
--                         (retry, or the existing admin cancel).
-- cancellation_settlements.chk_cancel_settle_rider
--                         rider fees may now be up to Rs. 100 (was 60).
--
-- Only adds tables, columns and a wider check, and seeds the two new
-- pricing tables. No balance, ledger row or existing order is changed.
-- Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS delivery_fee_rates (
  category    ENUM('student','academic','non-academic') NOT NULL PRIMARY KEY,
  normal_fee  DECIMAL(10,2)  NOT NULL,
  rainy_fee   DECIMAL(10,2)  NOT NULL,
  updated_by  VARCHAR(36)    NULL,
  updated_at  DATETIME       NOT NULL,
  CONSTRAINT chk_fee_rates CHECK (normal_fee >= 0 AND rainy_fee >= normal_fee AND rainy_fee <= 100),
  CONSTRAINT fk_fee_rates_admin FOREIGN KEY (updated_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO delivery_fee_rates (category, normal_fee, rainy_fee, updated_by, updated_at) VALUES
  ('student', 20.00, 30.00, NULL, UTC_TIMESTAMP()),
  ('academic', 50.00, 60.00, NULL, UTC_TIMESTAMP()),
  ('non-academic', 10.00, 30.00, NULL, UTC_TIMESTAMP());

CREATE TABLE IF NOT EXISTS pricing_changes (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  changed_at   DATETIME        NOT NULL,
  changed_by   VARCHAR(36)     NULL,                 -- the admin; NULL only for the starting rows
  field        ENUM('weather_mode','rate') NOT NULL,
  category     ENUM('student','academic','non-academic') NULL,
  rate_column  ENUM('normal','rainy') NULL,
  old_value    VARCHAR(20)     NULL,
  new_value    VARCHAR(20)     NOT NULL,
  note         VARCHAR(120)    NULL,
  KEY idx_pricing_changes_at (changed_at),
  CONSTRAINT fk_pricing_changes_admin FOREIGN KEY (changed_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- The history starts from today's rates (only when it is still empty).
INSERT INTO pricing_changes (changed_at, changed_by, field, category, rate_column, old_value, new_value, note)
SELECT UTC_TIMESTAMP(), NULL, 'rate', r.category, c.col, NULL,
       CAST(IF(c.col = 'normal', r.normal_fee, r.rainy_fee) AS CHAR), 'Starting rates'
  FROM delivery_fee_rates r
  CROSS JOIN (SELECT 'normal' AS col UNION ALL SELECT 'rainy') c
 WHERE NOT EXISTS (SELECT 1 FROM pricing_changes);

ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS fee_category       ENUM('student','academic','non-academic') NULL AFTER delivery_fee,
  ADD COLUMN IF NOT EXISTS fee_weather        ENUM('normal','rainy') NULL AFTER fee_category,
  ADD COLUMN IF NOT EXISTS fee_normal         DECIMAL(10,2) NULL AFTER fee_weather,
  ADD COLUMN IF NOT EXISTS fee_rain_surcharge DECIMAL(10,2) NULL AFTER fee_normal;

ALTER TABLE orders DROP CONSTRAINT IF EXISTS chk_orders_fee_parts;
ALTER TABLE orders
  ADD CONSTRAINT chk_orders_fee_parts CHECK (fee_normal IS NULL
                                             OR (fee_rain_surcharge >= 0 AND delivery_fee = fee_normal + fee_rain_surcharge));

ALTER TABLE cancellation_settlements DROP CONSTRAINT IF EXISTS chk_cancel_settle_rider;
ALTER TABLE cancellation_settlements
  ADD CONSTRAINT chk_cancel_settle_rider CHECK (rider_paid >= 0 AND rider_paid <= rider_fee AND rider_fee <= 100);

CREATE TABLE IF NOT EXISTS delivery_problems (
  id           VARCHAR(36)    NOT NULL PRIMARY KEY,
  order_id     VARCHAR(12)    NOT NULL,
  job_id       VARCHAR(36)    NOT NULL,
  courier_id   VARCHAR(36)    NOT NULL,
  reason       ENUM('no_answer','address','refused','other') NOT NULL,
  note         VARCHAR(200)   NULL,
  status       ENUM('open','resolved','cancelled') NOT NULL DEFAULT 'open',
  created_at   DATETIME       NOT NULL,
  resolved_by  VARCHAR(36)    NULL,
  resolved_at  DATETIME       NULL,
  resolve_note VARCHAR(200)   NULL,
  KEY idx_delivery_problems_open (status, created_at),
  KEY idx_delivery_problems_order (order_id),
  CONSTRAINT fk_dp_order FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_dp_job FOREIGN KEY (job_id) REFERENCES courier_jobs (id) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_dp_courier FOREIGN KEY (courier_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_dp_admin FOREIGN KEY (resolved_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
