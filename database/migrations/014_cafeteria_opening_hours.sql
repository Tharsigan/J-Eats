-- =============================================================
-- Migration 014: cafeteria opening hours (owner's decision, 11 Dec 2026).
--
-- Every cafeteria opens at 6:00 AM and closes at 8:00 PM unless its own
-- cafeteria admin changes the times. 8:00 PM is a hard limit: no closing
-- time after it can be saved, and the API treats any older stored time
-- later than 8:00 PM as 8:00 PM (backend/catalog.py), so existing rows do
-- not need rewriting.
--
-- vendors.opens_at   new, "6:00 AM" for every cafeteria (same text format
--                    as closes_at).
-- vendors.closes_at  default for NEW cafeterias becomes "8:00 PM". Existing
--                    closing times are left exactly as they are.
--
-- Only adds a column and changes a default. Touches no money table.
-- Safe to run again.
-- =============================================================

ALTER TABLE vendors
  ADD COLUMN IF NOT EXISTS opens_at VARCHAR(10) NOT NULL DEFAULT '6:00 AM' AFTER open_now;

ALTER TABLE vendors
  ALTER COLUMN closes_at SET DEFAULT '8:00 PM';
