-- =============================================================
-- Migration 010: Joe, the J-Eats AI assistant.
--
-- ai_conversations   a user's chats with Joe (many per user). Deleted
--                    with the user, on request, or AI_RETENTION_DAYS
--                    after the last message.
-- ai_messages        the text of each chat, in order. Goes when its
--                    conversation goes.
-- ai_feedback        thumbs up / down on one of Joe's answers.
-- ai_user_state      per user: which privacy notice version they
--                    accepted, and the short lease that lets one Joe
--                    request run at a time.
-- ai_usage_counters  atomic per-window counters for Joe's limits
--                    (per user and for the whole platform).
-- ai_requests        one row per message sent to Joe: status, tokens,
--                    latency, tools. No message text. Kept
--                    AI_METRICS_RETENTION_DAYS for the admin dashboard.
-- ai_settings        single row: the admin on/off switch.
--
-- Only adds tables. Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS ai_conversations (
  id               VARCHAR(40)   NOT NULL,
  user_id          VARCHAR(36)   NOT NULL,
  title            VARCHAR(80)   NOT NULL DEFAULT '',
  language         VARCHAR(8)    NULL,
  created_at       DATETIME      NOT NULL,
  last_message_at  DATETIME      NOT NULL,
  PRIMARY KEY (id),
  KEY idx_ai_conv_user (user_id, last_message_at),
  KEY idx_ai_conv_last (last_message_at),
  CONSTRAINT fk_ai_conv_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ai_messages (
  seq                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  id                 VARCHAR(40)   NOT NULL,
  conversation_id    VARCHAR(40)   NOT NULL,
  role               ENUM('user','model') NOT NULL,
  content            TEXT          NOT NULL,
  refs_json          TEXT          NULL,
  client_message_id  VARCHAR(40)   NULL,
  reply_to           VARCHAR(40)   NULL,
  status             ENUM('ok','blocked','error','pending') NOT NULL DEFAULT 'ok',
  created_at         DATETIME      NOT NULL,
  PRIMARY KEY (seq),
  UNIQUE KEY uq_ai_msg_id (id),
  UNIQUE KEY uq_ai_msg_client (conversation_id, client_message_id),
  KEY idx_ai_msg_conv (conversation_id, seq),
  CONSTRAINT fk_ai_msg_conv FOREIGN KEY (conversation_id) REFERENCES ai_conversations (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ai_feedback (
  message_id  VARCHAR(40)  NOT NULL,
  user_id     VARCHAR(36)  NOT NULL,
  rating      ENUM('up','down') NOT NULL,
  comment     VARCHAR(500) NULL,
  created_at  DATETIME     NOT NULL,
  PRIMARY KEY (message_id, user_id),
  KEY idx_ai_feedback_time (created_at),
  CONSTRAINT fk_ai_feedback_msg FOREIGN KEY (message_id) REFERENCES ai_messages (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_ai_feedback_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ai_user_state (
  user_id             VARCHAR(36)  NOT NULL,
  notice_version      INT          NULL,
  notice_accepted_at  DATETIME     NULL,
  busy_until          DATETIME     NULL,
  busy_token          VARCHAR(40)  NULL,
  PRIMARY KEY (user_id),
  CONSTRAINT fk_ai_state_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ai_usage_counters (
  scope         VARCHAR(80)  NOT NULL,
  window_start  DATETIME     NOT NULL,
  requests      INT          NOT NULL DEFAULT 0,
  tokens        BIGINT       NOT NULL DEFAULT 0,
  updated_at    DATETIME     NOT NULL,
  PRIMARY KEY (scope, window_start),
  KEY idx_ai_usage_window (window_start)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ai_requests (
  id               BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id          VARCHAR(36)   NOT NULL,
  role             VARCHAR(20)   NOT NULL,
  conversation_id  VARCHAR(40)   NULL,
  model            VARCHAR(60)   NULL,
  status           VARCHAR(20)   NOT NULL,
  error_code       VARCHAR(40)   NULL,
  input_tokens     INT           NOT NULL DEFAULT 0,
  output_tokens    INT           NOT NULL DEFAULT 0,
  tool_calls       INT           NOT NULL DEFAULT 0,
  tools_used       VARCHAR(255)  NULL,
  latency_ms       INT           NOT NULL DEFAULT 0,
  language         VARCHAR(8)    NULL,
  created_at       DATETIME      NOT NULL,
  PRIMARY KEY (id),
  KEY idx_ai_req_time (created_at),
  KEY idx_ai_req_user (user_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ai_settings (
  id          TINYINT      NOT NULL DEFAULT 1,
  enabled     BOOLEAN      NOT NULL DEFAULT TRUE,
  updated_by  VARCHAR(36)  NULL,
  updated_at  DATETIME     NULL,
  PRIMARY KEY (id),
  CONSTRAINT chk_ai_settings_single_row CHECK (id = 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO ai_settings (id, enabled) VALUES (1, TRUE);
