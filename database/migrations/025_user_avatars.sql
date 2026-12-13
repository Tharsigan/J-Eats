-- =============================================================
-- Migration 025: profile pictures.
--
-- users.avatar_url   "/media/avatars/<32 hex>.<jpg|png|webp>" once the account
--                    uploads a profile picture; NULL shows the initials.
--
-- Only adds a column. Touches no money table. Safe to run again.
-- =============================================================

ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_url VARCHAR(255) NULL AFTER phone;
