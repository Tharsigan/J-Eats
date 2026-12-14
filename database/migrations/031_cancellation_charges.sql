-- =============================================================
-- Migration 031: outstanding rider charges and their audit trail
-- (owner's decisions, 13 Dec 2026: the wallet is optional; riders are
-- compensated for a cancel by how far the delivery had got).
--
-- rider_fee_claims   one row per order: what a customer (or cafeteria) owes a
--                    rider, either an unpaid cash fee at the door
--                    (origin unpaid_cash) or a cancellation charge
--                    (origin cancellation): the cafeteria's when its J Eats
--                    balance couldn't cover the rider at the cancel, or the
--                    customer's when an admin found the customer responsible.
--                    Never taken from a wallet automatically; an admin records
--                    how it was settled.
--   fee_basis        the order's saved delivery fee the compensation comes
--                    from (amount = 100% of it). NULL for older rows.
--   confirmed_at/by  an admin confirmed the charge is owed. From then until
--                    it is settled or rejected, the customer can't place new
--                    orders (routes/orders.py, charges.ordering_block).
--   settled_via      how it was settled: wallet (only with the customer's
--                    say-so and only from money already there), cash (paid
--                    to J Eats, with a reference) or cafeteria (charged to
--                    the cafeteria's J Eats balance instead).
--   settle_reference the receipt or note for the collection.
-- rider_fee_claim_actions  every step on a charge: who (the admin's id),
--                    what, how much, why, and the status before and after.
--
-- Structure only: no money table is written. Existing claims keep their
-- status; their new columns stay NULL. Safe to run again.
-- =============================================================

ALTER TABLE rider_fee_claims
  ADD COLUMN IF NOT EXISTS fee_basis        DECIMAL(10,2) NULL AFTER origin,
  ADD COLUMN IF NOT EXISTS confirmed_at     DATETIME      NULL AFTER resolve_note,
  ADD COLUMN IF NOT EXISTS confirmed_by     VARCHAR(36)   NULL AFTER confirmed_at,
  ADD COLUMN IF NOT EXISTS settled_via      ENUM('wallet','cash','cafeteria') NULL AFTER confirmed_by,
  ADD COLUMN IF NOT EXISTS settle_reference VARCHAR(80)   NULL AFTER settled_via,
  ADD CONSTRAINT fk_rfc_confirmed_by FOREIGN KEY IF NOT EXISTS fk_rfc_confirmed_by (confirmed_by) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE;

CREATE TABLE IF NOT EXISTS rider_fee_claim_actions (
  id           BIGINT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
  claim_id     VARCHAR(36)   NOT NULL,
  order_id     VARCHAR(12)   NOT NULL,
  actor_id     VARCHAR(36)   NULL,            -- the admin (NULL: the system, when the charge was opened)
  action       ENUM('opened','confirmed','collected','rejected') NOT NULL,
  amount       DECIMAL(10,2) NOT NULL,
  via          ENUM('wallet','cash','cafeteria') NULL,
  reason       VARCHAR(300)  NULL,
  from_status  VARCHAR(20)   NULL,
  to_status    VARCHAR(20)   NOT NULL,
  created_at   DATETIME      NOT NULL,
  KEY idx_rfc_actions_claim (claim_id, id),
  KEY idx_rfc_actions_order (order_id),
  CONSTRAINT fk_rfc_actions_claim FOREIGN KEY (claim_id) REFERENCES rider_fee_claims (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
