-- =============================================================
-- Migration 018: the schema for the approved payment rules
-- (owner's decisions R1 to R11 and U1 to U10, 11 Dec 2026; plan v4.2 §9).
--
-- Structure only. Nothing reads these columns or tables until the later
-- phases ship, so applying this changes nothing a user sees.
--
-- orders.rider_fee_guarantee     the rider fee this order holds in the
--                                customer's wallet (R1). NULL on older
--                                orders: the hold for those keeps today's
--                                rule (the fee, cash delivery only). Not
--                                backfilled; the runner forbids writing
--                                orders, and no backfill is needed.
-- orders.cod_verify_by           the cash-delivery verification deadline,
--                                naive UTC (R7). NULL on older orders,
--                                which keep slot − 60 minutes.
-- orders.kitchen_accept_by       when the kitchen must accept by, naive UTC
--                                (U10). NULL keeps the older timeout rules.
-- checkout_requests              one row per checkout idempotency key, so a
--                                repeated checkout returns the same orders.
-- vendors.accepts_cash_topups    which cafeterias may take counter top-ups
--                                (R2). Every cafeteria starts off.
-- counter_topup_requests         the customer's one-time top-up code.
--                                Only one open code per customer, and an
--                                open code is unique.
-- counter_topup_confirmations    the staff side: who confirmed (the
--                                signed-in account), the staff member's
--                                name (U8), the receipt, the amount and any
--                                reversal. One per request and per payment.
-- platform_settings              counter top-up limits: Rs. 20 to 5,000 a
--                                top-up, Rs. 10,000 a customer per Colombo
--                                day (U6).
-- rider_fee_claims               origin (unpaid cash or cancellation) and the
--                                payer an admin chose: customer or cafeteria
--                                (R8, U3), with the reason and the admin.
-- cancellation_settlements       rider_status (none, paid, claim) and who
--                                chose the payer and why.
-- vendor_settlements.direction   to the cafeteria, or collected from it
--                                (counter top-up cash, U9). Existing rows are
--                                payouts, which is the default.
-- refunds.settled_via            card or wallet, once a refund is settled (U5).
--
-- Writes no money table (wallets, ledger, payments, orders, ...). The two
-- UPDATEs below touch rider_fee_claims and cancellation_settlements only,
-- and only rows not yet updated. Safe to run again.
-- =============================================================

-- ---- orders ------------------------------------------------------------
ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS rider_fee_guarantee DECIMAL(10,2) NULL AFTER rider_fee_hold_until,
  ADD COLUMN IF NOT EXISTS cod_verify_by       DATETIME      NULL AFTER rider_fee_guarantee,
  ADD COLUMN IF NOT EXISTS kitchen_accept_by   DATETIME      NULL AFTER cod_verify_by,
  ADD KEY IF NOT EXISTS idx_orders_cod_verify (status, cod_verify_by),
  ADD KEY IF NOT EXISTS idx_orders_kitchen_by (status, kitchen_accept_by);

ALTER TABLE orders DROP CONSTRAINT IF EXISTS chk_orders_fee_guarantee;
ALTER TABLE orders
  ADD CONSTRAINT chk_orders_fee_guarantee CHECK (rider_fee_guarantee IS NULL OR rider_fee_guarantee >= 0);

-- ---- idempotent checkout -------------------------------------------------
CREATE TABLE IF NOT EXISTS checkout_requests (
  customer_id      VARCHAR(36)  NOT NULL,
  idempotency_key  VARCHAR(64)  NOT NULL,
  payment_ref      VARCHAR(20)  NOT NULL,
  created_at       DATETIME     NOT NULL,
  PRIMARY KEY (customer_id, idempotency_key),
  KEY idx_checkout_requests_ref (payment_ref),
  CONSTRAINT fk_checkout_requests_customer FOREIGN KEY (customer_id) REFERENCES users (id)
    ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---- counter cash top-ups ------------------------------------------------
ALTER TABLE vendors
  ADD COLUMN IF NOT EXISTS accepts_cash_topups BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS counter_topup_requests (
  id             VARCHAR(36)    NOT NULL PRIMARY KEY,
  customer_id    VARCHAR(36)    NOT NULL,
  code           VARCHAR(6)     NOT NULL,   -- VARCHAR: an indexed generated column may not read a CHAR (its value would depend on sql_mode)
  amount         DECIMAL(10,2)  NOT NULL,
  status         ENUM('open','used','cancelled','expired') NOT NULL DEFAULT 'open',
  created_at     DATETIME       NOT NULL,
  expires_at     DATETIME       NOT NULL,
  closed_at      DATETIME       NULL,
  -- Set only while the request is open, so the UNIQUE keys apply to open requests alone.
  open_code      VARCHAR(6)     AS (IF(status = 'open', code, NULL)) PERSISTENT,
  open_customer  VARCHAR(36)    AS (IF(status = 'open', customer_id, NULL)) PERSISTENT,
  UNIQUE KEY uq_ctr_open_code (open_code),
  UNIQUE KEY uq_ctr_open_customer (open_customer),
  KEY idx_ctr_customer (customer_id, status),
  KEY idx_ctr_expiry (status, expires_at),
  CONSTRAINT chk_ctr_amount CHECK (amount > 0),
  CONSTRAINT chk_ctr_expiry CHECK (expires_at > created_at),
  -- ON UPDATE RESTRICT: MariaDB refuses a cascading foreign key on a column a stored generated column reads.
  CONSTRAINT fk_ctr_customer FOREIGN KEY (customer_id) REFERENCES users (id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS counter_topup_confirmations (
  request_id       VARCHAR(36)    NOT NULL PRIMARY KEY,
  payment_id       VARCHAR(36)    NOT NULL,
  customer_id      VARCHAR(36)    NOT NULL,
  vendor_id        VARCHAR(36)    NOT NULL,
  verified_by      VARCHAR(36)    NOT NULL,   -- the signed-in cafeteria account, never taken from the request body
  staff_name       VARCHAR(80)    NOT NULL,   -- the person at the counter (U8)
  receipt_ref      VARCHAR(40)    NOT NULL,
  amount           DECIMAL(10,2)  NOT NULL,
  idempotency_key  VARCHAR(64)    NULL,
  confirmed_at     DATETIME       NOT NULL,
  reversed_at      DATETIME       NULL,
  reversed_by      VARCHAR(36)    NULL,
  reversal_reason  VARCHAR(200)   NULL,
  UNIQUE KEY uq_ctc_payment (payment_id),
  UNIQUE KEY uq_ctc_receipt (vendor_id, receipt_ref),
  UNIQUE KEY uq_ctc_idem (verified_by, idempotency_key),
  KEY idx_ctc_daily (customer_id, confirmed_at),
  CONSTRAINT chk_ctc_amount CHECK (amount > 0),
  CONSTRAINT chk_ctc_staff CHECK (CHAR_LENGTH(TRIM(staff_name)) >= 2),
  CONSTRAINT chk_ctc_reversal CHECK ((reversed_at IS NULL) = (reversed_by IS NULL)),
  CONSTRAINT fk_ctc_request FOREIGN KEY (request_id) REFERENCES counter_topup_requests (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_ctc_payment FOREIGN KEY (payment_id) REFERENCES payments (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_ctc_customer FOREIGN KEY (customer_id) REFERENCES users (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_ctc_vendor FOREIGN KEY (vendor_id) REFERENCES vendors (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_ctc_verifier FOREIGN KEY (verified_by) REFERENCES users (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  -- RESTRICT both ways: chk_ctc_reversal reads reversed_by, and MariaDB refuses a CHECK on a
  -- column with a cascading foreign key (clearing it alone would also break the check).
  CONSTRAINT fk_ctc_reverser FOREIGN KEY (reversed_by) REFERENCES users (id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

ALTER TABLE platform_settings
  ADD COLUMN IF NOT EXISTS counter_topup_min       DECIMAL(10,2) NOT NULL DEFAULT 20.00,
  ADD COLUMN IF NOT EXISTS counter_topup_max       DECIMAL(10,2) NOT NULL DEFAULT 5000.00,
  ADD COLUMN IF NOT EXISTS counter_topup_daily_max DECIMAL(10,2) NOT NULL DEFAULT 10000.00;

ALTER TABLE platform_settings DROP CONSTRAINT IF EXISTS chk_settings_topup;
ALTER TABLE platform_settings
  ADD CONSTRAINT chk_settings_topup CHECK (counter_topup_min > 0 AND counter_topup_min <= counter_topup_max
                                           AND counter_topup_max <= counter_topup_daily_max);

-- ---- rider compensation: origin and payer ----------------------------------
ALTER TABLE rider_fee_claims
  ADD COLUMN IF NOT EXISTS origin          ENUM('unpaid_cash','cancellation') NOT NULL DEFAULT 'unpaid_cash' AFTER customer_id,
  ADD COLUMN IF NOT EXISTS payer_type      ENUM('customer','cafeteria') NOT NULL DEFAULT 'customer' AFTER origin,
  ADD COLUMN IF NOT EXISTS payer_vendor_id VARCHAR(36)  NULL AFTER payer_type,
  ADD COLUMN IF NOT EXISTS reason          VARCHAR(200) NULL AFTER payer_vendor_id,
  ADD COLUMN IF NOT EXISTS selected_by     VARCHAR(36)  NULL AFTER reason,
  ADD CONSTRAINT fk_rfc_payer_vendor FOREIGN KEY IF NOT EXISTS fk_rfc_payer_vendor (payer_vendor_id) REFERENCES vendors (id)
    ON DELETE RESTRICT ON UPDATE RESTRICT,   -- RESTRICT: chk_rfc_payer reads this column
  ADD CONSTRAINT fk_rfc_selected_by FOREIGN KEY IF NOT EXISTS fk_rfc_selected_by (selected_by) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE;

ALTER TABLE rider_fee_claims DROP CONSTRAINT IF EXISTS chk_rfc_payer;
ALTER TABLE rider_fee_claims
  ADD CONSTRAINT chk_rfc_payer CHECK ((payer_type = 'cafeteria') = (payer_vendor_id IS NOT NULL));

-- Claims opened by a cancellation (settlement._open_claim writes exactly this note).
UPDATE rider_fee_claims
   SET origin = 'cancellation'
 WHERE origin = 'unpaid_cash'
   AND note = 'Cancelled after the rider accepted; the customer''s wallet did not cover the fee.';

ALTER TABLE cancellation_settlements
  ADD COLUMN IF NOT EXISTS rider_status            ENUM('none','paid','claim') NOT NULL DEFAULT 'none' AFTER rider_payer,
  ADD COLUMN IF NOT EXISTS rider_payer_selected_by VARCHAR(36)  NULL AFTER rider_status,
  ADD COLUMN IF NOT EXISTS rider_payer_reason      VARCHAR(200) NULL AFTER rider_payer_selected_by,
  ADD CONSTRAINT fk_cancel_settle_payer_by FOREIGN KEY IF NOT EXISTS fk_cancel_settle_payer_by (rider_payer_selected_by)
    REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE;

-- What already happened to the rider on earlier cancels.
UPDATE cancellation_settlements
   SET rider_status = CASE WHEN rider_paid > 0 THEN 'paid'
                           WHEN rider_fee > rider_paid AND rider_payer <> 'none' THEN 'claim'
                           ELSE 'none' END
 WHERE rider_status = 'none';

-- ---- cafeteria settlements and refunds -------------------------------------
ALTER TABLE vendor_settlements
  ADD COLUMN IF NOT EXISTS direction ENUM('to_vendor','from_vendor') NOT NULL DEFAULT 'to_vendor' AFTER vendor_id;

ALTER TABLE refunds
  ADD COLUMN IF NOT EXISTS settled_via ENUM('card','wallet') NULL AFTER status;
