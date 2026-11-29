-- =============================================================
-- Migration 004: accounts, email and security (roadmap Phase 1).
--
-- users.email_verified_at  when the user clicked the link in their
--                          confirmation email. Every account that already
--                          exists is marked verified (its created_at), so
--                          nobody who signed up before this change is locked
--                          out or hidden from the admin approvals list.
-- users.token_version      bumped on logout, password change/reset and
--                          suspension; login tokens carry it, so older
--                          tokens stop working at once.
-- email_outbox             every email the API sends. Requests only add a
--                          row; a background sender delivers it, so a slow
--                          mail server never blocks a request.
-- email_verifications      one-time links for confirming an email address.
-- password_resets          one-time links for choosing a new password.
--                          Both store only a SHA-256 hash of the token.
-- auth_rate_limits         recent sign-in / sign-up / email attempts, used to
--                          slow down password guessing and email flooding.
--                          Keys are SHA-256 hashes, not raw emails or IPs.
--
-- Only adds columns and tables, and fills the new verified column for
-- existing accounts. Safe to run again.
-- =============================================================

ALTER TABLE users
  ADD COLUMN IF NOT EXISTS email_verified_at DATETIME NULL AFTER email,
  ADD COLUMN IF NOT EXISTS token_version INT UNSIGNED NOT NULL DEFAULT 0;

-- Existing accounts count as verified. Runs once (the runner records it),
-- and is harmless if re-run after a failure because no new-style
-- unverified sign-ups can exist before this migration has finished.
UPDATE users SET email_verified_at = COALESCE(created_at, CURRENT_TIMESTAMP) WHERE email_verified_at IS NULL;

CREATE TABLE IF NOT EXISTS email_outbox (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  to_email        VARCHAR(190) NOT NULL,
  to_name         VARCHAR(120) NULL,
  subject         VARCHAR(255) NOT NULL,
  body_text       MEDIUMTEXT   NULL,
  body_html       MEDIUMTEXT   NULL,
  kind            VARCHAR(40)  NOT NULL,          -- verify_email, password_reset, password_changed, ...
  user_id         VARCHAR(40)  NULL,
  has_secret      BOOLEAN      NOT NULL DEFAULT FALSE, -- body holds a one-time link: wiped after sending
  status          ENUM('pending', 'sending', 'sent', 'failed') NOT NULL DEFAULT 'pending',
  attempts        INT UNSIGNED NOT NULL DEFAULT 0,
  last_error      VARCHAR(500) NULL,
  claim_token     CHAR(32)     NULL,
  claimed_at      DATETIME     NULL,
  next_attempt_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  sent_at         DATETIME     NULL,
  created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_email_outbox_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  KEY idx_email_outbox_due (status, next_attempt_at),
  KEY idx_email_outbox_claim (claim_token)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS email_verifications (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id     VARCHAR(40)  NOT NULL,
  email       VARCHAR(190) NOT NULL,              -- the address the link confirms
  token_hash  CHAR(64)     NOT NULL,
  expires_at  DATETIME     NOT NULL,
  used_at     DATETIME     NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_email_verifications_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  UNIQUE KEY uq_email_verifications_token (token_hash),
  KEY idx_email_verifications_user (user_id, used_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS password_resets (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  user_id     VARCHAR(40)  NOT NULL,
  token_hash  CHAR(64)     NOT NULL,
  expires_at  DATETIME     NOT NULL,
  used_at     DATETIME     NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_password_resets_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  UNIQUE KEY uq_password_resets_token (token_hash),
  KEY idx_password_resets_user (user_id, used_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS auth_rate_limits (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  bucket      VARCHAR(40)  NOT NULL,              -- e.g. login_identifier, register_ip
  key_hash    CHAR(64)     NOT NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_auth_rate_limits_lookup (bucket, key_hash, created_at),
  KEY idx_auth_rate_limits_age (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
