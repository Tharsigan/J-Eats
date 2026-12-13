-- =============================================================
-- Migration 026: phone notifications (Web Push).
--
-- push_subscriptions  one row per browser/phone that turned on alerts:
--                     the push service endpoint and its two keys (p256dh,
--                     auth). Removed when the user turns alerts off, signs out
--                     on that device, or the push service says it is gone.
--
-- Only adds a table. Touches no money table. Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS push_subscriptions (
  id            VARCHAR(40)  NOT NULL PRIMARY KEY,
  user_id       VARCHAR(36)  NOT NULL,
  endpoint      VARCHAR(700) NOT NULL,
  endpoint_hash CHAR(64)     NOT NULL,
  p256dh        VARCHAR(200) NOT NULL,
  auth          VARCHAR(100) NOT NULL,
  device        VARCHAR(120) NULL,
  created_at    DATETIME     NOT NULL,
  last_used_at  DATETIME     NULL,
  failures      INT          NOT NULL DEFAULT 0,
  UNIQUE KEY uq_push_endpoint (endpoint_hash),
  KEY idx_push_user (user_id),
  CONSTRAINT fk_push_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
