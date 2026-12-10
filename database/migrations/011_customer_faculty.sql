-- =============================================================
-- Migration 011: faculty for student customers.
--
-- users.faculty   the faculty a Customer -> University student belongs
--                 to, as a short code such as 'applied-sciences' (the
--                 list and the display names live in backend/faculties.py
--                 and lib/faculties.ts). Required at registration for
--                 students only. Staff, riders, cafeterias and admins
--                 keep it NULL.
--
-- Students who registered before this change stay NULL: admins see them
-- under "Faculty not set", and they sign in exactly as before.
-- The index lets admins count and filter students by faculty.
--
-- Only adds a column and an index. Safe to run again.
-- =============================================================

ALTER TABLE users
  ADD COLUMN IF NOT EXISTS faculty VARCHAR(40) NULL AFTER customer_sub_role;

CREATE INDEX IF NOT EXISTS idx_users_faculty ON users (role, customer_sub_role, faculty);
