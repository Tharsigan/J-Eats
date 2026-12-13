-- =============================================================
-- Migration 029: several deliveries at once per rider (backend/batching.py)
--
-- platform_settings.max_active_jobs_per_rider
--                      the owner asked (13 Dec 2026) for riders to hold up
--                      to 10 deliveries at once. The setting stays the
--                      admin's (System Settings, 1 to 10); the API never
--                      allows more than 10. Raised from the old default 1
--                      to 10 only where it was still 1; any other value an
--                      admin chose is kept. New installs default to 10.
-- rider_route_plans    the order of stops last recommended to each rider,
--                      so the route only changes when a new order is
--                      clearly faster. One row per rider; no positions and
--                      no customer data are stored in it.
--
-- Every order keeps its own courier_jobs row, handover code, timestamps and
-- payout: no job, order or money table changes here.
-- =============================================================

ALTER TABLE platform_settings
  MODIFY COLUMN max_active_jobs_per_rider TINYINT NOT NULL DEFAULT 10;

UPDATE platform_settings SET max_active_jobs_per_rider = 10 WHERE max_active_jobs_per_rider = 1;

CREATE TABLE IF NOT EXISTS rider_route_plans (
  courier_id   VARCHAR(36)  NOT NULL PRIMARY KEY,
  stop_keys    TEXT         NOT NULL,
  computed_at  DATETIME     NOT NULL,
  CONSTRAINT fk_route_plan_rider FOREIGN KEY (courier_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB;
