-- =============================================================
-- Migration 009: analytics and courier performance (roadmap Phase 6).
--
-- job_offers           one row each time a rider answers a delivery job:
--                      accepted, declined, or released (accepted, then
--                      not collected in time and given back by the
--                      background job). Acceptance rate is worked out
--                      from it. Older jobs are copied in: accepted from
--                      courier_jobs, declined from job_declines.
-- inventory_movements.reason
--                      gains 'waste': food thrown away, recorded by the
--                      cafeteria, so waste is counted apart from
--                      corrections.
-- platform_settings.delivery_target_minutes
--                      a delivery is "on time" when the rider brings it
--                      within this many minutes of accepting the job
--                      (default 30).
-- Indexes so the dashboards add up in MariaDB, not row by row in Python:
--   orders (created_at), orders (vendor_id, created_at),
--   order_status_history (status, at),
--   courier_jobs (courier_id, completed_at), users (role, created_at),
--   reviews (created_at), service_ratings (created_at).
--
-- Only adds tables, columns, an enum value and indexes, and copies the
-- older answers into job_offers. Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS job_offers (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  job_id      VARCHAR(36)  NOT NULL,
  courier_id  VARCHAR(36)  NOT NULL,
  response    ENUM('accepted','declined','released') NOT NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  KEY idx_job_offers_courier (courier_id, created_at),
  KEY idx_job_offers_job (job_id),
  KEY idx_job_offers_created (created_at),
  CONSTRAINT fk_job_offers_job FOREIGN KEY (job_id) REFERENCES courier_jobs (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_job_offers_courier FOREIGN KEY (courier_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Older answers. Declines carry no time of their own, so they take the job's.
INSERT INTO job_offers (job_id, courier_id, response, created_at)
SELECT j.id, j.courier_id, 'accepted', COALESCE(j.accepted_at, j.created_at)
FROM courier_jobs j
WHERE j.courier_id IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM job_offers o WHERE o.job_id = j.id AND o.courier_id = j.courier_id AND o.response = 'accepted');

INSERT INTO job_offers (job_id, courier_id, response, created_at)
SELECT d.job_id, d.courier_id, 'declined', j.created_at
FROM job_declines d JOIN courier_jobs j ON j.id = d.job_id
WHERE NOT EXISTS (SELECT 1 FROM job_offers o WHERE o.job_id = d.job_id AND o.courier_id = d.courier_id AND o.response = 'declined');

ALTER TABLE inventory_movements
  MODIFY reason ENUM('sale','cancel','restock','adjustment','opening','waste') NOT NULL;

ALTER TABLE platform_settings
  ADD COLUMN IF NOT EXISTS delivery_target_minutes SMALLINT UNSIGNED NOT NULL DEFAULT 30 AFTER preorder_reminder_minutes;

ALTER TABLE orders
  ADD INDEX IF NOT EXISTS idx_orders_created (created_at),
  ADD INDEX IF NOT EXISTS idx_orders_vendor_created (vendor_id, created_at);

ALTER TABLE order_status_history
  ADD INDEX IF NOT EXISTS idx_history_status (status, at);

ALTER TABLE courier_jobs
  ADD INDEX IF NOT EXISTS idx_jobs_courier_completed (courier_id, completed_at);

ALTER TABLE users
  ADD INDEX IF NOT EXISTS idx_users_role_created (role, created_at);

ALTER TABLE reviews
  ADD INDEX IF NOT EXISTS idx_reviews_created (created_at);

ALTER TABLE service_ratings
  ADD INDEX IF NOT EXISTS idx_service_ratings_created (created_at);
