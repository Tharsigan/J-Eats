-- =============================================================
-- Migration 037: security alerts (Campus Shield, phases E + F).
--
-- security_alerts   practical alerts derived from audit signals
--   (repeated failures, rate limits, admin security actions).
--   Deduped by fingerprint so ordinary noise does not flood admins.
--   Append-oriented: admins may acknowledge / close, never edit body.
--
-- Only adds. Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS security_alerts (
  id               VARCHAR(36)  NOT NULL,
  created_at       DATETIME(3)  NOT NULL,
  severity         ENUM('info','warning','critical') NOT NULL DEFAULT 'warning',
  category         VARCHAR(64)  NOT NULL,
  title            VARCHAR(200) NOT NULL,
  body             VARCHAR(500) NOT NULL,
  actor_id         VARCHAR(36)  NULL,
  target_type      VARCHAR(32)  NULL,
  target_id        VARCHAR(64)  NULL,
  audit_event_id   VARCHAR(36)  NULL,
  status           ENUM('open','acknowledged','closed') NOT NULL DEFAULT 'open',
  fingerprint      VARCHAR(64)  NOT NULL,
  count            INT UNSIGNED NOT NULL DEFAULT 1,
  last_seen_at     DATETIME(3)  NOT NULL,
  acknowledged_at  DATETIME(3)  NULL,
  acknowledged_by  VARCHAR(36)  NULL,
  PRIMARY KEY (id),
  KEY idx_sa_fingerprint_status (fingerprint, status),
  KEY idx_sa_created (created_at),
  KEY idx_sa_status_sev (status, severity, last_seen_at),
  KEY idx_sa_category (category, last_seen_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
