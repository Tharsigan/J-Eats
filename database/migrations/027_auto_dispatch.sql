-- =============================================================
-- Migration 027: automatic rider assignment (backend/dispatch.py).
--
-- rider_presence     one row per online rider who shares their location
--                    while waiting for jobs: the latest valid campus fix and
--                    the server time it arrived. Used only to pick the
--                    nearest rider for a new job; never shown to customers or
--                    cafeterias. Deleted when the rider goes offline.
-- courier_jobs       offered_to / offer_expires_at: the one rider a job is
--                    offered to right now, and until when. offer_count: how
--                    many riders it was offered to. live_offer_courier (a
--                    stored generated column with a UNIQUE key) lets a rider
--                    hold at most one live offer, so two jobs can never be
--                    offered to the same rider at once.
-- job_offers         adds 'offered', 'expired' (no answer in time) and
--                    'assigned' (an admin assigned the job by hand).
-- platform_settings  auto_dispatch_enabled (on), dispatch_offer_seconds (60),
--                    dispatch_max_offers (3 riders, then the open job board),
--                    dispatch_presence_fresh_s (120: older locations are not
--                    used) and dispatch_radius_m (3000).
--
-- Only adds. Open jobs stay on the job board as before. Touches no money table.
-- =============================================================

CREATE TABLE IF NOT EXISTS rider_presence (
  courier_id   VARCHAR(36)   NOT NULL PRIMARY KEY,
  lat          DECIMAL(9,6)  NOT NULL,
  lng          DECIMAL(9,6)  NOT NULL,
  accuracy_m   SMALLINT UNSIGNED NULL,
  fix_at       DATETIME(3)   NULL,
  received_at  DATETIME(3)   NOT NULL,
  KEY idx_presence_received (received_at),
  CONSTRAINT fk_presence_courier FOREIGN KEY (courier_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

ALTER TABLE courier_jobs
  ADD COLUMN IF NOT EXISTS offered_to       VARCHAR(36) NULL,
  ADD COLUMN IF NOT EXISTS offer_expires_at DATETIME    NULL,
  ADD COLUMN IF NOT EXISTS offer_count      TINYINT UNSIGNED NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS live_offer_courier VARCHAR(36) AS (IF(status = 'open', offered_to, NULL)) STORED;

ALTER TABLE courier_jobs
  ADD UNIQUE KEY IF NOT EXISTS uq_jobs_one_live_offer (live_offer_courier),
  ADD KEY IF NOT EXISTS idx_jobs_offer_expiry (status, offer_expires_at);

ALTER TABLE job_offers
  MODIFY COLUMN response ENUM('accepted','declined','released','offered','expired','assigned') NOT NULL;

ALTER TABLE platform_settings
  ADD COLUMN IF NOT EXISTS auto_dispatch_enabled     BOOLEAN NOT NULL DEFAULT TRUE,
  ADD COLUMN IF NOT EXISTS dispatch_offer_seconds    SMALLINT UNSIGNED NOT NULL DEFAULT 60,
  ADD COLUMN IF NOT EXISTS dispatch_max_offers       TINYINT UNSIGNED NOT NULL DEFAULT 3,
  ADD COLUMN IF NOT EXISTS dispatch_presence_fresh_s SMALLINT UNSIGNED NOT NULL DEFAULT 120,
  ADD COLUMN IF NOT EXISTS dispatch_radius_m         INT UNSIGNED NOT NULL DEFAULT 3000;
