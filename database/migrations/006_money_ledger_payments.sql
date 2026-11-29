-- =============================================================
-- Migration 006: money (roadmap Phase 3).
--
-- financial_transactions   the ledger. One row per movement on one
--                          account (a user wallet, a cafeteria, the
--                          platform or a fundraising stall), with the
--                          account's balance after it. Linked to the
--                          user, vendor, order and stall involved.
--                          `external` marks money entering or leaving
--                          J Eats (card, bank transfer); every other row
--                          has a matching row on another account, so
--                          internal rows always net to zero.
--                          `ledger_type` marks the rows the admin Ledger
--                          page lists (sale, payout, topup, refund,
--                          donation), so its response stays the same.
-- finance_accounts         balances of the accounts that are not user
--                          wallets: one per cafeteria ('vendor:<id>', what
--                          J Eats owes it) and 'platform' (J Eats' own).
--                          User wallets stay in `wallets`, stalls in
--                          `stalls.raised`.
-- vendors.commission_rate  percent of the food subtotal J Eats keeps.
-- orders.commission_rate   the rate when the order was placed.
-- orders.settled_at        when the cafeteria was credited (on delivery).
-- vendor_settlements       payouts to cafeterias.
-- payout_requests          rider withdrawal requests an admin approves.
-- promo_codes              promo codes (were hard-coded).
-- payments                 card payments and top-ups, simulated or through
--                          the PayHere gateway.
--
-- Existing data: every wallet and stall gets an 'opening' row for its
-- current balance, and the old ledger_entries rows are copied in as
-- 'legacy' rows (no account, so they never change a balance). The
-- ledger_entries table is kept but no longer written.
--
-- Only adds columns, tables and rows. Safe to run again.
-- =============================================================

ALTER TABLE vendors
  ADD COLUMN IF NOT EXISTS commission_rate DECIMAL(5,2) NOT NULL DEFAULT 10.00;

ALTER TABLE vendors
  ADD CONSTRAINT IF NOT EXISTS chk_vendors_commission CHECK (commission_rate >= 0 AND commission_rate <= 100);

ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS commission_rate DECIMAL(5,2) NULL AFTER promo_code,
  ADD COLUMN IF NOT EXISTS settled_at DATETIME NULL AFTER commission_rate;

CREATE TABLE IF NOT EXISTS finance_accounts (
  id          VARCHAR(48)    NOT NULL PRIMARY KEY,   -- 'platform' or 'vendor:<vendor id>'
  kind        ENUM('vendor','platform') NOT NULL,
  vendor_id   VARCHAR(36)    NULL,
  balance     DECIMAL(12,2)  NOT NULL DEFAULT 0.00,  -- a cafeteria's can go below 0 (it owes J Eats for cash orders)
  updated_at  DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_finance_accounts_vendor (vendor_id),
  CONSTRAINT fk_finance_accounts_vendor FOREIGN KEY (vendor_id) REFERENCES vendors (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO finance_accounts (id, kind, vendor_id, balance) VALUES ('platform', 'platform', NULL, 0);
INSERT IGNORE INTO finance_accounts (id, kind, vendor_id, balance)
  SELECT CONCAT('vendor:', id), 'vendor', id, 0 FROM vendors;

CREATE TABLE IF NOT EXISTS financial_transactions (
  id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  account_type   ENUM('wallet','vendor','platform','stall','legacy') NOT NULL,
  account_id     VARCHAR(48)    NULL,                -- user id, 'vendor:<id>', 'platform', stall id; NULL for legacy
  kind           ENUM('opening','sale','cash_sale','payment','refund','topup','rider_earning','withdrawal',
                      'donation','vendor_earning','platform_fee','settlement','legacy') NOT NULL,
  direction      ENUM('credit','debit') NOT NULL,     -- from the account's side
  amount         DECIMAL(12,2)  NOT NULL,
  balance_after  DECIMAL(12,2)  NULL,                 -- NULL only for legacy rows
  external       BOOLEAN        NOT NULL DEFAULT FALSE,
  method         ENUM('wallet','card','cash','bank','internal') NULL,
  user_id        VARCHAR(36)    NULL,                 -- customer or rider involved
  vendor_id      VARCHAR(36)    NULL,
  order_id       VARCHAR(12)    NULL,
  stall_id       VARCHAR(36)    NULL,
  ledger_type    ENUM('sale','payout','topup','refund','donation') NULL,
  party          VARCHAR(120)   NULL,                 -- name shown on the Ledger page
  ref            VARCHAR(40)    NULL,                 -- order id, payment ref, payout id ...
  label          VARCHAR(160)   NULL,
  legacy_id      VARCHAR(36)    NULL,                 -- ledger_entries.id for copied rows
  created_by     VARCHAR(36)    NULL,                 -- admin who made a manual entry (settlement, payout)
  created_at     DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_fin_legacy (legacy_id),
  KEY idx_fin_account (account_type, account_id, id),
  KEY idx_fin_ledger (ledger_type, created_at),
  KEY idx_fin_kind (kind, created_at),
  KEY idx_fin_order (order_id),
  KEY idx_fin_created (created_at),
  CONSTRAINT fk_fin_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_fin_vendor FOREIGN KEY (vendor_id) REFERENCES vendors (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_fin_order FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_fin_stall FOREIGN KEY (stall_id) REFERENCES stalls (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_fin_created_by FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_fin_amount CHECK (amount > 0),
  CONSTRAINT chk_fin_balance CHECK (account_type = 'legacy' OR balance_after IS NOT NULL)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Opening balances, so every account's rows add up to its balance today.
INSERT INTO financial_transactions (account_type, account_id, kind, direction, amount, balance_after, external,
                                    method, user_id, label, created_at)
  SELECT 'wallet', w.user_id, 'opening', 'credit', w.balance, w.balance, TRUE, 'internal', w.user_id,
         'Opening balance', UTC_TIMESTAMP()
  FROM wallets w
  WHERE w.balance > 0
    AND NOT EXISTS (SELECT 1 FROM financial_transactions f
                    WHERE f.account_type = 'wallet' AND f.account_id = w.user_id);

INSERT INTO financial_transactions (account_type, account_id, kind, direction, amount, balance_after, external,
                                    method, stall_id, label, created_at)
  SELECT 'stall', s.id, 'opening', 'credit', s.raised, s.raised, TRUE, 'internal', s.id,
         'Opening balance', UTC_TIMESTAMP()
  FROM stalls s
  WHERE s.raised > 0
    AND NOT EXISTS (SELECT 1 FROM financial_transactions f
                    WHERE f.account_type = 'stall' AND f.account_id = s.id);

-- The old ledger, kept visible on the Ledger page.
INSERT INTO financial_transactions (account_type, account_id, kind, direction, amount, balance_after, external,
                                    ledger_type, party, ref, label, legacy_id, created_at)
  SELECT 'legacy', NULL, 'legacy', IF(l.type IN ('payout','refund'), 'debit', 'credit'), l.amount, NULL, FALSE,
         l.type, l.party, l.ref, 'Before the Phase 3 ledger', l.id, l.created_at
  FROM ledger_entries l
  WHERE l.amount > 0
    AND NOT EXISTS (SELECT 1 FROM financial_transactions f WHERE f.legacy_id = l.id);

CREATE TABLE IF NOT EXISTS vendor_settlements (
  id          VARCHAR(36)    NOT NULL PRIMARY KEY,
  seq         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,  -- order of entry (several can share a second)
  vendor_id   VARCHAR(36)    NOT NULL,
  amount      DECIMAL(12,2)  NOT NULL,
  method      ENUM('bank','cash') NOT NULL DEFAULT 'bank',
  reference   VARCHAR(80)    NULL,                    -- bank transfer reference
  note        VARCHAR(255)   NULL,
  created_by  VARCHAR(36)    NULL,
  created_at  DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_settlements_seq (seq),
  KEY idx_settlements_vendor (vendor_id, created_at),
  CONSTRAINT fk_settlements_vendor FOREIGN KEY (vendor_id) REFERENCES vendors (id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_settlements_admin FOREIGN KEY (created_by) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_settlements_amount CHECK (amount > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS payout_requests (
  id             VARCHAR(36)    NOT NULL PRIMARY KEY,
  seq            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,  -- order of entry
  courier_id     VARCHAR(36)    NOT NULL,
  amount         DECIMAL(12,2)  NOT NULL,
  status         ENUM('pending','approved','rejected') NOT NULL DEFAULT 'pending',
  bank_reference VARCHAR(80)    NULL,
  reject_reason  VARCHAR(255)   NULL,
  requested_at   DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  decided_at     DATETIME       NULL,
  decided_by     VARCHAR(36)    NULL,
  UNIQUE KEY uq_payouts_seq (seq),
  KEY idx_payouts_status (status, requested_at),
  KEY idx_payouts_courier (courier_id, requested_at),
  CONSTRAINT fk_payouts_courier FOREIGN KEY (courier_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_payouts_admin FOREIGN KEY (decided_by) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_payouts_amount CHECK (amount > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS promo_codes (
  code             VARCHAR(20)    NOT NULL PRIMARY KEY,  -- upper case
  description      VARCHAR(160)   NOT NULL,
  kind             ENUM('percent','fixed','free_delivery') NOT NULL,
  value            DECIMAL(10,2)  NOT NULL DEFAULT 0,    -- percent, or Rs. for fixed; unused for free_delivery
  max_discount     DECIMAL(10,2)  NULL,
  min_subtotal     DECIMAL(10,2)  NOT NULL DEFAULT 0,
  first_order_only BOOLEAN        NOT NULL DEFAULT FALSE,
  per_user_limit   INT UNSIGNED   NULL,                  -- checkouts per customer
  max_uses         INT UNSIGNED   NULL,                  -- checkouts in total
  starts_at        DATETIME       NULL,                  -- UTC
  ends_at          DATETIME       NULL,
  active           BOOLEAN        NOT NULL DEFAULT TRUE,
  created_at       DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_promo_value CHECK (value >= 0 AND (kind <> 'percent' OR value <= 100)),
  CONSTRAINT chk_promo_max CHECK (max_discount IS NULL OR max_discount >= 0),
  CONSTRAINT chk_promo_min CHECK (min_subtotal >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO promo_codes (code, description, kind, value, max_discount, min_subtotal, first_order_only) VALUES
  ('FIRSTBITE', '20% off your first order, up to Rs. 350', 'percent', 20, 350, 0, TRUE),
  ('CAMPUSCREW', 'Free delivery on orders over Rs. 1,500', 'free_delivery', 0, NULL, 1500, FALSE);

ALTER TABLE orders
  ADD KEY IF NOT EXISTS idx_orders_promo (promo_code, customer_id),
  ADD KEY IF NOT EXISTS idx_orders_payment_ref (payment_ref);

CREATE TABLE IF NOT EXISTS payments (
  id                  VARCHAR(36)    NOT NULL PRIMARY KEY,
  ref                 VARCHAR(20)    NOT NULL,          -- orders.payment_ref, or the top-up ref
  purpose             ENUM('order','topup') NOT NULL,
  user_id             VARCHAR(36)    NOT NULL,
  amount              DECIMAL(12,2)  NOT NULL,
  refunded_amount     DECIMAL(12,2)  NOT NULL DEFAULT 0,
  currency            CHAR(3)        NOT NULL DEFAULT 'LKR',
  provider            ENUM('simulated','payhere') NOT NULL,
  status              ENUM('pending','paid','failed','cancelled','refunded') NOT NULL DEFAULT 'pending',
  provider_payment_id VARCHAR(64)    NULL,
  status_message      VARCHAR(255)   NULL,
  created_at          DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  paid_at             DATETIME       NULL,
  updated_at          DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_payments_ref (ref),
  KEY idx_payments_status (status, created_at),
  KEY idx_payments_user (user_id, created_at),
  CONSTRAINT fk_payments_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT chk_payments_amount CHECK (amount > 0 AND refunded_amount >= 0 AND refunded_amount <= amount)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
