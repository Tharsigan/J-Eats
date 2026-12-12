-- =============================================================
-- Migration 024: customer-rider chat.
--
-- order_messages       one row per message. courier_id + assignment_no say
--                      which rider assignment a message belongs to, so a rider
--                      who lost the job can't read the next rider's chat.
--                      client_id de-duplicates retried sends. The id is also
--                      the live stream's event id. Bodies are wiped after
--                      chat_retention_days.
-- order_message_reads  each participant's read pointer (never moves back).
--
-- Only creates tables. Touches no money table. Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS order_messages (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  order_id      VARCHAR(12) NOT NULL,
  courier_id    VARCHAR(36) NULL,
  assignment_no SMALLINT UNSIGNED NOT NULL DEFAULT 1,
  sender_id     VARCHAR(36) NULL,
  sender_role   ENUM('customer','courier','system') NOT NULL,
  kind          ENUM('text','quick','system') NOT NULL DEFAULT 'text',
  body          VARCHAR(500) NULL,
  client_id     VARCHAR(36) NULL,
  created_at    DATETIME(3) NOT NULL,
  purged_at     DATETIME NULL,
  UNIQUE KEY uq_messages_client (sender_id, client_id),
  KEY idx_messages_order (order_id, id),
  KEY idx_messages_assignment (order_id, assignment_no, id),
  KEY idx_messages_created (created_at),
  CONSTRAINT fk_messages_order  FOREIGN KEY (order_id)  REFERENCES orders (id) ON DELETE CASCADE,
  CONSTRAINT fk_messages_sender FOREIGN KEY (sender_id) REFERENCES users (id)  ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS order_message_reads (
  order_id     VARCHAR(12) NOT NULL,
  user_id      VARCHAR(36) NOT NULL,
  last_read_id BIGINT UNSIGNED NOT NULL DEFAULT 0,
  read_at      DATETIME(3) NOT NULL,
  PRIMARY KEY (order_id, user_id),
  CONSTRAINT fk_msg_reads_order FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE CASCADE,
  CONSTRAINT fk_msg_reads_user  FOREIGN KEY (user_id)  REFERENCES users (id)  ON DELETE CASCADE
) ENGINE=InnoDB;
