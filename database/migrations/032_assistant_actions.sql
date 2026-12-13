-- =============================================================
-- Migration 032: Joe 2.0 confirmed actions.
--
-- ai_actions   one row per action Joe prepared for a user (place an
--              order, add to cart, report a problem, a rider job step,
--              a kitchen step). Joe never runs one on its own: the user
--              confirms it on a card, then the server calls the existing
--              J-Eats route as that user and records what happened.
--              The row is the audit trail: who, what, the quote shown,
--              when it was confirmed and the verified result.
--
-- Status: proposed -> running -> succeeded | failed, or proposed ->
-- cancelled | expired. The proposed -> running step is one conditional
-- UPDATE, so an action runs at most once.
--
-- Only adds a table. Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS ai_actions (
  id               VARCHAR(40)  NOT NULL,
  user_id          VARCHAR(36)  NOT NULL,
  conversation_id  VARCHAR(40)  NULL,
  kind             VARCHAR(32)  NOT NULL,
  status           ENUM('proposed','running','succeeded','failed','cancelled','expired') NOT NULL DEFAULT 'proposed',
  payload_json     TEXT         NOT NULL,
  quote_json       MEDIUMTEXT   NULL,
  result_json      TEXT         NULL,
  created_at       DATETIME     NOT NULL,
  updated_at       DATETIME     NOT NULL,
  expires_at       DATETIME     NOT NULL,
  confirmed_at     DATETIME     NULL,
  completed_at     DATETIME     NULL,
  PRIMARY KEY (id),
  KEY idx_ai_actions_user (user_id, created_at),
  KEY idx_ai_actions_created (created_at),
  CONSTRAINT fk_ai_actions_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_ai_actions_conv FOREIGN KEY (conversation_id) REFERENCES ai_conversations (id)
    ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
