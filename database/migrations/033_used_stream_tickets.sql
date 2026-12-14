-- =============================================================
-- Migration 033: single-use stream tickets across API workers
-- (Campus Shield, phase A).
--
-- used_tickets   the id (jti) of every live-stream and notification-stream
--                ticket that has been used. The ticket is refused if its id
--                is already here, so a copied ticket cannot open a second
--                stream, even on another gunicorn worker. Rows are only
--                needed until the ticket expires (60 s); the background job
--                deletes old ones.
--
-- Only adds a table. Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS used_tickets (
  jti         VARCHAR(64) NOT NULL,
  expires_at  DATETIME    NOT NULL,
  PRIMARY KEY (jti),
  KEY idx_used_tickets_expiry (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
