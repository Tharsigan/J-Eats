-- =============================================================
-- Migration 005: orders, inventory and queue (roadmap Phase 2).
--
-- order_status_history.actor_id / actor_role
--                          who made each status change (a user, or
--                          'system' for the background jobs). Older rows
--                          stay NULL: nobody recorded it back then.
-- orders.pickup_token      the number the counter calls out, 1, 2, 3 ...
--                          per cafeteria per day (token_date, campus time).
-- orders.handover_code     4-digit code for delivery orders. Only the
--                          customer sees it; the rider types it in to
--                          finish the delivery.
-- orders.reminder_sent_at  when the pre-order reminder went out.
-- courier_jobs.accepted_at / picked_at / handover_attempts
--                          used to reopen jobs a rider accepted but never
--                          collected, and to stop code guessing.
-- menu_items.low_stock_threshold  notify the cafeteria at or below this.
-- menu_items.auto_hidden   hidden because stock hit 0 (shown again on
--                          restock). A manual hide leaves it FALSE.
-- menu_items.daily_opening_stock / opening_stock_date
--                          optional: reset stock to this number once a day.
-- inventory_movements      every stock change: sale, cancel, restock,
--                          adjustment, opening.
-- platform_settings.accept_timeout_minutes / job_abandon_minutes /
--   preorder_reminder_minutes  timings for the background jobs.
--
-- Only adds columns and tables. Safe to run again.
-- =============================================================

ALTER TABLE order_status_history
  ADD COLUMN IF NOT EXISTS actor_id VARCHAR(36) NULL AFTER note,
  ADD COLUMN IF NOT EXISTS actor_role ENUM('customer','courier','cafeteria','admin','system') NULL AFTER actor_id;

-- Separate statement: FOREIGN KEY IF NOT EXISTS keeps a re-run harmless.
ALTER TABLE order_status_history
  ADD CONSTRAINT fk_history_actor FOREIGN KEY IF NOT EXISTS (actor_id) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE;

ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS pickup_token SMALLINT UNSIGNED NULL AFTER payment_ref,
  ADD COLUMN IF NOT EXISTS token_date DATE NULL AFTER pickup_token,
  ADD COLUMN IF NOT EXISTS handover_code CHAR(4) NULL AFTER token_date,
  ADD COLUMN IF NOT EXISTS reminder_sent_at DATETIME NULL AFTER reviewed;

ALTER TABLE orders
  ADD UNIQUE KEY IF NOT EXISTS uq_orders_pickup_token (vendor_id, token_date, pickup_token),
  ADD KEY IF NOT EXISTS idx_orders_status_created (status, created_at);

ALTER TABLE courier_jobs
  ADD COLUMN IF NOT EXISTS accepted_at DATETIME NULL AFTER created_at,
  ADD COLUMN IF NOT EXISTS picked_at DATETIME NULL AFTER accepted_at,
  ADD COLUMN IF NOT EXISTS handover_attempts TINYINT UNSIGNED NOT NULL DEFAULT 0 AFTER picked_at;

ALTER TABLE menu_items
  ADD COLUMN IF NOT EXISTS low_stock_threshold INT NOT NULL DEFAULT 3 AFTER stock,
  ADD COLUMN IF NOT EXISTS daily_opening_stock INT NULL AFTER low_stock_threshold,
  ADD COLUMN IF NOT EXISTS opening_stock_date DATE NULL AFTER daily_opening_stock,
  ADD COLUMN IF NOT EXISTS auto_hidden BOOLEAN NOT NULL DEFAULT FALSE AFTER available;

ALTER TABLE menu_items
  ADD CONSTRAINT IF NOT EXISTS chk_menu_low_stock CHECK (low_stock_threshold >= 0),
  ADD CONSTRAINT IF NOT EXISTS chk_menu_opening_stock CHECK (daily_opening_stock IS NULL OR daily_opening_stock >= 0);

CREATE TABLE IF NOT EXISTS inventory_movements (
  id           BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  item_id      VARCHAR(36)  NOT NULL,
  vendor_id    VARCHAR(36)  NOT NULL,
  reason       ENUM('sale','cancel','restock','adjustment','opening') NOT NULL,
  change_qty   INT          NOT NULL,              -- negative for sales and stock taken away
  stock_after  INT          NOT NULL,
  order_id     VARCHAR(12)  NULL,
  actor_id     VARCHAR(36)  NULL,                  -- NULL for system changes
  note         VARCHAR(255) NULL,
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_movements_item FOREIGN KEY (item_id) REFERENCES menu_items (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_movements_vendor FOREIGN KEY (vendor_id) REFERENCES vendors (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_movements_order FOREIGN KEY (order_id) REFERENCES orders (id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_movements_actor FOREIGN KEY (actor_id) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_movements_stock CHECK (stock_after >= 0),
  KEY idx_movements_vendor (vendor_id, created_at),
  KEY idx_movements_item (item_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

ALTER TABLE platform_settings
  ADD COLUMN IF NOT EXISTS accept_timeout_minutes SMALLINT UNSIGNED NOT NULL DEFAULT 20,
  ADD COLUMN IF NOT EXISTS job_abandon_minutes SMALLINT UNSIGNED NOT NULL DEFAULT 15,
  ADD COLUMN IF NOT EXISTS preorder_reminder_minutes SMALLINT UNSIGNED NOT NULL DEFAULT 30;
