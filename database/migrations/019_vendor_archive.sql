-- =============================================================
-- Migration 019: retire a cafeteria without deleting it.
--
-- vendors.archived_at  NULL for every cafeteria in use. A date means the
--                      cafeteria has been retired: customers no longer see
--                      it in the cafeteria list or the menu, and Joe does not
--                      suggest it, but its orders, payments, reviews and
--                      ledger rows keep pointing at it, so order history and
--                      the finance pages stay correct.
--
-- Deleting a cafeteria row is not safe once it has orders or money rows
-- (orders, payments, finance_accounts and settlements all reference it).
-- backend/demo_canteens.py uses this column to replace the old demo
-- cafeterias with the eight demo canteens.
--
-- Only adds a column and an index. Every existing cafeteria stays visible
-- (archived_at NULL). Touches no money table. Safe to run again.
-- =============================================================

ALTER TABLE vendors
  ADD COLUMN IF NOT EXISTS archived_at DATETIME NULL DEFAULT NULL;

ALTER TABLE vendors
  ADD INDEX IF NOT EXISTS idx_vendors_archived (archived_at);
