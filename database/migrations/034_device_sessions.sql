-- =============================================================
-- Migration 034: device sessions (Campus Shield, phase B).
--
-- user_sessions   one row per sign-in (a browser or phone). The login token
--                 carries the row's id (`sid`), and every request checks the
--                 row, so one device can be signed out on its own, sessions
--                 can be listed in Profile > Security, and a session that sits
--                 idle too long ends.
--
--   expires_at      absolute end (the token's own expiry).
--   idle_minutes    the session ends after this long without a request.
--   last_seen_at    written at most once a minute.
--   revoked_at      set when the person signs this device out, signs out
--                   everywhere, changes or resets the password, or an admin
--                   suspends the account; revoke_reason says which.
--   device_label    "Chrome on Android" (from the User-Agent; never the full string).
--   ip_prefix       coarse network only: 203.0.113.x or 2001:db8:1::/48.
--   device_hash     SHA-256 of user + browser + OS + network, to notice a new
--                   device (sign-in alert). Not reversible to the IP address.
--   reauth_at       when the person last re-entered their password (and MFA
--                   code) on this session, for sensitive actions.
--   mfa_at          when this session passed MFA (phase C).
--
-- Never stores the token itself. Only adds a table. Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS user_sessions (
  id             VARCHAR(40)  NOT NULL,
  user_id        VARCHAR(36)  NOT NULL,
  created_at     DATETIME     NOT NULL,
  last_seen_at   DATETIME     NOT NULL,
  expires_at     DATETIME     NOT NULL,
  idle_minutes   INT UNSIGNED NOT NULL,
  revoked_at     DATETIME     NULL,
  revoke_reason  VARCHAR(40)  NULL,
  device_label   VARCHAR(80)  NOT NULL DEFAULT 'Unknown device',
  ip_prefix      VARCHAR(64)  NULL,
  device_hash    CHAR(64)     NOT NULL,
  reauth_at      DATETIME     NULL,
  mfa_at         DATETIME     NULL,
  PRIMARY KEY (id),
  KEY idx_user_sessions_user (user_id, revoked_at, expires_at),
  KEY idx_user_sessions_device (user_id, device_hash, created_at),
  KEY idx_user_sessions_expiry (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
