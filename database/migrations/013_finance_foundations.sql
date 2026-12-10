-- =============================================================
-- Migration 013: money foundations (rider pricing, wallet and
-- payments plan, stages 1-4).
--
-- Only adds. No existing balance, ledger row, order, snapshot or
-- rate is changed; migrate.py checks every balance before and
-- after and refuses the migration if any money total moves.
--
-- orders.money_model           'v1' = today's settlement (every order
--                              that exists now gets 'v1' as the column
--                              default; nothing is rewritten). 'v2' is
--                              reserved for the journal-based settlement
--                              of a later stage.
-- platform_settings.commission_enabled
--                              FALSE: J-Eats charges no commission. New
--                              orders snapshot a commission rate of 0.
--                              Orders placed before keep their own
--                              snapshot. vendors.commission_rate is kept
--                              (not changed) for a possible future model.
-- journal_entries              one row per money event, with a unique
--                              idempotency key, so the same event can
--                              never be posted twice. Its ledger rows
--                              must add up to zero.
-- financial_transactions.journal_id
--                              the journal a ledger row belongs to;
--                              NULL for rows written before this
--                              migration.
-- =============================================================

ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS money_model ENUM('v1','v2') NOT NULL DEFAULT 'v1' AFTER settled_at;

ALTER TABLE platform_settings
  ADD COLUMN IF NOT EXISTS commission_enabled BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS journal_entries (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  idempotency_key  VARCHAR(80)    NOT NULL,
  kind             VARCHAR(40)    NOT NULL,
  order_id         VARCHAR(12)    NULL,
  created_by       VARCHAR(36)    NULL,
  created_at       DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_journal_key (idempotency_key),
  KEY idx_journal_order (order_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

ALTER TABLE financial_transactions
  ADD COLUMN IF NOT EXISTS journal_id BIGINT UNSIGNED NULL AFTER id,
  ADD KEY IF NOT EXISTS idx_fin_journal (journal_id);
