-- =============================================================
-- Migration 016: cancellation settlement, cafeteria-verified cash
-- payments and refund records (owner's decision, 11 Dec 2026:
-- "spec rules").
--
-- Cancellation rules (backend/settlement.py):
--   * before the kitchen accepts: the customer gets all the food money back
--   * after the kitchen accepts, when the customer is at fault: the
--     cafeteria keeps 50% of the food, the customer gets 50% back
--   * when the cafeteria (or J Eats) is at fault: full refund
--   * once a rider has accepted the job, the rider gets the delivery fee:
--     from the customer's wallet (customer at fault) or from the cafeteria
--
-- Cash on delivery (owner's revised architecture, 11 Dec 2026): the rider
-- never carries food money. A cash delivery order is paid in full at the
-- cafeteria counter and verified there by staff at least one hour before
-- its delivery slot; the rider collects only the delivery fee. The
-- counter payment is a row in `payments` (provider 'cafeteria') with the
-- receipt number, the staff member and the time. The customer's wallet
-- still guarantees the rider fee (unchanged).
--
-- payments: provider 'cafeteria'; vendor_id, receipt_ref (unique per
--           cafeteria), verified_by, verified_at
-- cancellation_settlements   one row per cancelled order: stage, fault, split
-- refunds                    every refund with its source (online, wallet,
--                            cafeteria_direct) and status: card refunds stay
--                            'pending' until staff record that they sent them,
--                            cafeteria cash refunds until the cafeteria
--                            records that it handed the cash back
-- New ledger kinds: cancel_retention, rider_compensation.
-- Foreign keys for rider_fee_claims.
--
-- Only adds columns, tables, enum values and keys. No balance, ledger row or
-- existing value is changed. Safe to run again.
-- =============================================================

ALTER TABLE payments
  MODIFY COLUMN provider ENUM('simulated','payhere','cafeteria') NOT NULL,
  ADD COLUMN IF NOT EXISTS vendor_id   VARCHAR(36) NULL AFTER user_id,
  ADD COLUMN IF NOT EXISTS receipt_ref VARCHAR(40) NULL AFTER provider_payment_id,
  ADD COLUMN IF NOT EXISTS verified_by VARCHAR(36) NULL AFTER receipt_ref,
  ADD COLUMN IF NOT EXISTS verified_at DATETIME    NULL AFTER verified_by,
  ADD UNIQUE KEY IF NOT EXISTS uq_payments_receipt (vendor_id, receipt_ref),
  ADD CONSTRAINT fk_payments_vendor FOREIGN KEY IF NOT EXISTS fk_payments_vendor (vendor_id) REFERENCES vendors (id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  ADD CONSTRAINT fk_payments_verifier FOREIGN KEY IF NOT EXISTS fk_payments_verifier (verified_by) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE;

ALTER TABLE orders
  MODIFY COLUMN payment_status ENUM('paid','pending','refunded','part_refunded','refund_pending') NOT NULL DEFAULT 'pending';

ALTER TABLE financial_transactions
  MODIFY COLUMN kind ENUM('opening','sale','cash_sale','payment','refund','topup','rider_earning','withdrawal',
                          'donation','vendor_earning','platform_fee','settlement','legacy',
                          'cancel_retention','rider_compensation') NOT NULL;

ALTER TABLE wallet_transactions
  MODIFY COLUMN kind ENUM('topup','payment','refund','payout','earning','donation','withdrawal',
                          'compensation') NOT NULL;

CREATE TABLE IF NOT EXISTS cancellation_settlements (
  order_id          VARCHAR(12)    NOT NULL PRIMARY KEY,
  stage             ENUM('placed','accepted','preparing','ready','out_for_delivery') NOT NULL,
  rider_committed   BOOLEAN        NOT NULL DEFAULT FALSE,
  fault             ENUM('customer','cafeteria','system') NOT NULL,
  cancelled_by      VARCHAR(36)    NULL,
  cancelled_role    VARCHAR(20)    NOT NULL,
  food_total        DECIMAL(10,2)  NOT NULL,      -- what the food cost after any discount
  food_paid         DECIMAL(10,2)  NOT NULL,      -- what was paid for it (wallet, card or verified at the counter)
  cafeteria_kept    DECIMAL(10,2)  NOT NULL DEFAULT 0.00,
  customer_refund   DECIMAL(10,2)  NOT NULL DEFAULT 0.00,
  rider_id          VARCHAR(36)    NULL,
  rider_fee         DECIMAL(10,2)  NOT NULL DEFAULT 0.00,
  rider_paid        DECIMAL(10,2)  NOT NULL DEFAULT 0.00,
  rider_payer       ENUM('none','customer','cafeteria') NOT NULL DEFAULT 'none',
  created_at        DATETIME       NOT NULL,
  KEY idx_cancel_settle_rider (rider_id, created_at),
  CONSTRAINT fk_cancel_settle_order FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_cancel_settle_rider FOREIGN KEY (rider_id) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_cancel_settle_by FOREIGN KEY (cancelled_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_cancel_settle_split CHECK (cafeteria_kept >= 0 AND customer_refund >= 0
                                            AND cafeteria_kept + customer_refund = food_paid),
  CONSTRAINT chk_cancel_settle_rider CHECK (rider_paid >= 0 AND rider_paid <= rider_fee AND rider_fee <= 60)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS refunds (
  id              VARCHAR(36)    NOT NULL PRIMARY KEY,
  seq             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id        VARCHAR(12)    NOT NULL,
  customer_id     VARCHAR(36)    NOT NULL,
  source          ENUM('online','wallet','cafeteria_direct') NOT NULL,  -- the payment being refunded
  destination     ENUM('wallet','card','cash') NOT NULL,                -- where the money goes back
  amount          DECIMAL(10,2)  NOT NULL,
  status          ENUM('pending','completed','failed') NOT NULL,
  payment_ref     VARCHAR(20)    NULL,
  reference       VARCHAR(80)    NULL,   -- the gateway's refund reference, or the cafeteria's note, once done
  failure_reason  VARCHAR(255)   NULL,
  created_at      DATETIME       NOT NULL,
  resolved_at     DATETIME       NULL,
  resolved_by     VARCHAR(36)    NULL,
  UNIQUE KEY uq_refunds_seq (seq),
  UNIQUE KEY uq_refunds_order_source (order_id, source),
  KEY idx_refunds_status (status, created_at),
  CONSTRAINT fk_refunds_order FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_refunds_customer FOREIGN KEY (customer_id) REFERENCES users (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_refunds_admin FOREIGN KEY (resolved_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_refunds_amount CHECK (amount > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

ALTER TABLE rider_fee_claims
  ADD CONSTRAINT fk_rfc_order FOREIGN KEY IF NOT EXISTS fk_rfc_order (order_id) REFERENCES orders (id) ON DELETE CASCADE ON UPDATE CASCADE,
  ADD CONSTRAINT fk_rfc_courier FOREIGN KEY IF NOT EXISTS fk_rfc_courier (courier_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
  ADD CONSTRAINT fk_rfc_customer FOREIGN KEY IF NOT EXISTS fk_rfc_customer (customer_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
  ADD CONSTRAINT fk_rfc_admin FOREIGN KEY IF NOT EXISTS fk_rfc_admin (resolved_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE;
