-- =============================================================
-- Migration 015: rider fee paid in cash, wallet guarantee, rider
-- complaints and cafeteria-funded promos (owner's decisions, 11 Dec 2026).
--
-- J Eats takes nothing and pays nothing. On new delivery orders the
-- rider fee (Rs. 20/30 student, 50/60 academic, 10/30 non-academic,
-- normal/rainy) is paid by the customer to the rider in cash. The
-- customer's wallet must hold at least that fee as a guarantee while the
-- order is active and for 24 hours after delivery. If the customer does
-- not pay, the rider reports it and a J Eats admin can move the fee from
-- the customer's wallet to the rider's.
--
-- platform_settings.weather_mode   'normal' or 'rainy', set by the admin;
--                                  picks the rider fee column.
-- orders.rider_fee_hold_until      when the wallet guarantee for this
--                                  order ends (NULL while still active).
-- rider_fee_claims                 a rider's report that the customer did
--                                  not pay the fee, and the admin's answer.
-- promo_codes.vendor_id            the cafeteria that runs (and pays for)
--                                  the code. Codes without one are J Eats
--                                  codes and no longer work at checkout;
--                                  their rows are kept as they are.
--
-- Only adds columns and a table. No balance, ledger row or existing value
-- is changed. Safe to run again.
-- =============================================================

ALTER TABLE platform_settings
  ADD COLUMN IF NOT EXISTS weather_mode ENUM('normal','rainy') NOT NULL DEFAULT 'normal';

ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS rider_fee_hold_until DATETIME NULL;

ALTER TABLE promo_codes
  ADD COLUMN IF NOT EXISTS vendor_id VARCHAR(36) NULL AFTER code,
  ADD KEY IF NOT EXISTS idx_promo_vendor (vendor_id);

CREATE TABLE IF NOT EXISTS rider_fee_claims (
  id            VARCHAR(36)    NOT NULL PRIMARY KEY,
  order_id      VARCHAR(12)    NOT NULL,
  courier_id    VARCHAR(36)    NOT NULL,
  customer_id   VARCHAR(36)    NOT NULL,
  amount        DECIMAL(10,2)  NOT NULL,
  note          VARCHAR(300)   NULL,
  status        ENUM('open','approved','rejected') NOT NULL DEFAULT 'open',
  created_at    DATETIME       NOT NULL,
  resolved_at   DATETIME       NULL,
  resolved_by   VARCHAR(36)    NULL,
  resolve_note  VARCHAR(300)   NULL,
  UNIQUE KEY uq_rider_fee_claim_order (order_id),
  KEY idx_rider_fee_claims_status (status, created_at),
  KEY idx_rider_fee_claims_customer (customer_id, status),
  CONSTRAINT chk_rider_fee_claim_amount CHECK (amount > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
