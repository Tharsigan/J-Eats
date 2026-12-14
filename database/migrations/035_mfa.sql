-- =============================================================
-- Migration 035: two-step verification, MFA (Campus Shield, phase C).
--
-- user_mfa            one row per account that has set up a second step.
--   totp_secret_enc     the authenticator app secret, encrypted (AES-GCM,
--                       backend/mfa.py). Never stored or logged in clear.
--   totp_last_step      the last 30-second step accepted, so a code can't be
--                       used twice (replay).
--   *_enabled_at        which methods are on: authenticator app, email code,
--                       SMS code. NULL = off.
--   preferred           the method offered first at sign-in.
--
-- mfa_recovery_codes  ten one-time codes per account, stored as keyed hashes.
--
-- mfa_challenges      one row per second-step attempt: a sign-in waiting for
--                     its code, or a method being set up. Holds the keyed hash
--                     of an emailed or texted code (never the code), how many
--                     wrong tries and sends there were, and when it expires.
--                     A challenge is used once.
--
-- Only adds tables. Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS user_mfa (
  user_id            VARCHAR(36)  NOT NULL,
  totp_secret_enc    VARCHAR(255) NULL,
  totp_enabled_at    DATETIME     NULL,
  totp_last_step     BIGINT       NULL,
  email_enabled_at   DATETIME     NULL,
  sms_enabled_at     DATETIME     NULL,
  sms_phone          VARCHAR(20)  NULL,
  preferred          ENUM('totp','email','sms') NULL,
  updated_at         DATETIME     NOT NULL,
  PRIMARY KEY (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS mfa_recovery_codes (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  user_id     VARCHAR(36)  NOT NULL,
  code_hash   CHAR(64)     NOT NULL,
  created_at  DATETIME     NOT NULL,
  used_at     DATETIME     NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_mfa_recovery_hash (code_hash),
  KEY idx_mfa_recovery_user (user_id, used_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS mfa_challenges (
  id                  VARCHAR(40)  NOT NULL,
  user_id             VARCHAR(36)  NOT NULL,
  purpose             VARCHAR(20)  NOT NULL,
  method              VARCHAR(10)  NULL,
  code_hash           CHAR(64)     NULL,
  code_expires_at     DATETIME     NULL,
  pending_secret_enc  VARCHAR(255) NULL,
  attempts            INT UNSIGNED NOT NULL DEFAULT 0,
  sends               INT UNSIGNED NOT NULL DEFAULT 0,
  created_at          DATETIME     NOT NULL,
  expires_at          DATETIME     NOT NULL,
  consumed_at         DATETIME     NULL,
  PRIMARY KEY (id),
  KEY idx_mfa_challenges_user (user_id, purpose, created_at),
  KEY idx_mfa_challenges_expiry (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
