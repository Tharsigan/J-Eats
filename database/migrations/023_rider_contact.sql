-- =============================================================
-- Migration 023: rider contact, consent and dispatch settings.
--
-- users.phone_verified_at  reserved for SMS verification (later).
-- users.vehicle_mode       walk / bicycle / motorbike, for ETAs.
-- platform_settings        require_rider_phone (riders need a valid phone to
--                          register and accept jobs), job_open_status (when a
--                          delivery job opens: 'preparing' = early dispatch,
--                          'ready' = as before), no_rider_alert_minutes, and
--                          the tracking consent notice version.
--
-- Only adds. Existing phone numbers are not rewritten. Touches no money table.
-- =============================================================

ALTER TABLE users
  ADD COLUMN IF NOT EXISTS phone_verified_at DATETIME NULL,
  ADD COLUMN IF NOT EXISTS vehicle_mode ENUM('walk','bicycle','motorbike','other') NULL;

ALTER TABLE platform_settings
  ADD COLUMN IF NOT EXISTS require_rider_phone      BOOLEAN NOT NULL DEFAULT TRUE,
  ADD COLUMN IF NOT EXISTS job_open_status          ENUM('preparing','ready') NOT NULL DEFAULT 'preparing',
  ADD COLUMN IF NOT EXISTS no_rider_alert_minutes   SMALLINT UNSIGNED NOT NULL DEFAULT 10,
  ADD COLUMN IF NOT EXISTS tracking_consent_version VARCHAR(20) NOT NULL DEFAULT '2026-12-v1';

ALTER TABLE courier_jobs
  ADD COLUMN IF NOT EXISTS no_rider_alerted_at DATETIME NULL;
