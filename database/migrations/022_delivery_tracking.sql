-- =============================================================
-- Migration 022: drop-off point, real job distance, live tracking.
--
-- orders.drop_location_id / drop_lat / drop_lng / drop_note
--                    the customer's chosen drop-off point and the snapped
--                    handover coordinates, plus a note for the rider only.
--                    `destination` stays the text everyone already reads.
-- courier_jobs.route_distance_m
--                    canteen -> drop-off distance from the campus router
--                    (NULL when either end has no verified coordinates).
-- tracking_sessions  one per rider assignment of a delivery. A generated
--                    column allows at most ONE non-ended session per order.
-- tracking_points    sampled on-campus fixes, deleted after
--                    location_retention_days.
--
-- GPS never decides payment, delivery or settlement: nothing in the money or
-- order-status code reads these tables. Only adds. Touches no money table.
-- =============================================================

ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS drop_location_id VARCHAR(40)  NULL,
  ADD COLUMN IF NOT EXISTS drop_lat         DECIMAL(9,6) NULL,
  ADD COLUMN IF NOT EXISTS drop_lng         DECIMAL(9,6) NULL,
  ADD COLUMN IF NOT EXISTS drop_note        VARCHAR(255) NULL;

ALTER TABLE orders
  ADD KEY IF NOT EXISTS idx_orders_drop_location (drop_location_id);

ALTER TABLE courier_jobs
  ADD COLUMN IF NOT EXISTS route_distance_m INT NULL;

CREATE TABLE IF NOT EXISTS tracking_sessions (
  id                 VARCHAR(36) NOT NULL PRIMARY KEY,
  order_id           VARCHAR(12) NOT NULL,
  job_id             VARCHAR(36) NOT NULL,
  courier_id         VARCHAR(36) NOT NULL,
  assignment_no      SMALLINT UNSIGNED NOT NULL DEFAULT 1,
  status             ENUM('active','paused','ended') NOT NULL DEFAULT 'active',
  stage              ENUM('to_pickup','at_pickup','to_dropoff','at_dropoff','ended') NOT NULL DEFAULT 'to_pickup',
  active_order_id    VARCHAR(12) AS (IF(status <> 'ended', order_id, NULL)) STORED,
  consent_at         DATETIME NOT NULL,
  consent_version    VARCHAR(20) NOT NULL,
  started_at         DATETIME NOT NULL,
  ended_at           DATETIME NULL,
  end_reason         ENUM('delivered','cancelled','rider_stopped','job_lost','admin','expired') NULL,
  last_lat DECIMAL(9,6) NULL, last_lng DECIMAL(9,6) NULL,
  last_accuracy_m SMALLINT UNSIGNED NULL, last_heading SMALLINT NULL, last_speed_mps DECIMAL(5,2) NULL,
  last_fix_at        DATETIME(3) NULL,
  last_received_at   DATETIME(3) NULL,
  last_good_at       DATETIME(3) NULL,
  on_campus          BOOLEAN NOT NULL DEFAULT FALSE,
  clock_offset_ms    INT NULL,
  offset_samples     SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  anchor_lat DECIMAL(9,6) NULL, anchor_lng DECIMAL(9,6) NULL, anchor_accuracy_m SMALLINT UNSIGNED NULL,
  anchor_at          DATETIME(3) NULL,
  candidates         VARCHAR(600) NULL,
  reanchor_count     SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  geofence_hits      VARCHAR(120) NULL,
  route_version      INT UNSIGNED NOT NULL DEFAULT 0,
  route_geojson      MEDIUMTEXT NULL,
  route_distance_m   INT NULL,
  route_target       ENUM('pickup','dropoff') NULL,
  off_route_count    SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  rerouted_at        DATETIME NULL,
  remaining_m        INT NULL,
  eta_at             DATETIME NULL,
  arrived_pickup_at  DATETIME NULL,
  arrived_dropoff_at DATETIME NULL,
  travelled_m        INT UNSIGNED NOT NULL DEFAULT 0,
  flags              SET('low_accuracy','speed_jump','outside_campus','clock_skew','manual_arrival','late_fix') NOT NULL DEFAULT '',
  cust_lat DECIMAL(9,6) NULL, cust_lng DECIMAL(9,6) NULL, cust_accuracy_m SMALLINT UNSIGNED NULL,
  cust_received_at   DATETIME(3) NULL,
  cust_shared_until  DATETIME NULL,
  seq                BIGINT UNSIGNED NOT NULL DEFAULT 0,
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_tracking_one_active_per_order (active_order_id),
  KEY idx_tracking_order (order_id, assignment_no),
  KEY idx_tracking_courier (courier_id, status),
  KEY idx_tracking_active_seq (status, seq),
  KEY idx_tracking_ended (ended_at),
  CONSTRAINT fk_tracking_order   FOREIGN KEY (order_id)   REFERENCES orders (id)       ON DELETE CASCADE,
  CONSTRAINT fk_tracking_job     FOREIGN KEY (job_id)     REFERENCES courier_jobs (id) ON DELETE CASCADE,
  CONSTRAINT fk_tracking_courier FOREIGN KEY (courier_id) REFERENCES users (id)        ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS tracking_points (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  session_id  VARCHAR(36) NOT NULL,
  lat DECIMAL(9,6) NOT NULL, lng DECIMAL(9,6) NOT NULL,
  accuracy_m  SMALLINT UNSIGNED NULL,
  speed_mps   DECIMAL(5,2) NULL,
  heading     SMALLINT NULL,
  fix_at      DATETIME(3) NOT NULL,
  received_at DATETIME(3) NOT NULL,
  stage       ENUM('to_pickup','at_pickup','to_dropoff','at_dropoff') NOT NULL,
  flags       SET('low_accuracy','speed_jump','clock_skew','late_fix') NOT NULL DEFAULT '',
  KEY idx_points_session (session_id, fix_at),
  KEY idx_points_received (received_at),
  CONSTRAINT fk_points_session FOREIGN KEY (session_id) REFERENCES tracking_sessions (id) ON DELETE CASCADE
) ENGINE=InnoDB;
