-- =============================================================
-- Migration 021: campus geography for live tracking.
--
-- campus_locations  real coordinates (lat/lng) and the customer-facing
--                   entrance or handover point, a stable place_key (the
--                   places.ts / campus_places.geojson id), whether the point
--                   is offered as a delivery drop-off, the arrival geofence
--                   radius and where the coordinates came from. Coordinates
--                   stay NULL until verified (backend/data/campus_places.geojson,
--                   loaded by `python campus_geo.py --load`, or set by an admin):
--                   unverified places are never used for routing or drop-off.
-- platform_settings tracking intervals, freshness thresholds, accuracy and
--                   speed limits, and how long location points and chat
--                   messages are kept.
--
-- Only adds columns and indexes. Touches no money table. Safe to run again.
-- =============================================================

ALTER TABLE campus_locations
  ADD COLUMN IF NOT EXISTS lat            DECIMAL(9,6) NULL,
  ADD COLUMN IF NOT EXISTS lng            DECIMAL(9,6) NULL,
  ADD COLUMN IF NOT EXISTS entrance_lat   DECIMAL(9,6) NULL,
  ADD COLUMN IF NOT EXISTS entrance_lng   DECIMAL(9,6) NULL,
  ADD COLUMN IF NOT EXISTS place_key      VARCHAR(60)  NULL,
  ADD COLUMN IF NOT EXISTS is_dropoff     BOOLEAN      NOT NULL DEFAULT FALSE,
  ADD COLUMN IF NOT EXISTS geofence_m     SMALLINT UNSIGNED NOT NULL DEFAULT 40,
  ADD COLUMN IF NOT EXISTS geo_source     ENUM('surveyed','osm') NULL,
  ADD COLUMN IF NOT EXISTS geo_updated_by VARCHAR(36)  NULL,
  ADD COLUMN IF NOT EXISTS geo_updated_at DATETIME     NULL;

ALTER TABLE campus_locations
  ADD UNIQUE KEY IF NOT EXISTS uq_campus_locations_place_key (place_key),
  ADD KEY IF NOT EXISTS idx_campus_locations_dropoff (is_dropoff, active);

ALTER TABLE platform_settings
  ADD COLUMN IF NOT EXISTS tracking_interval_moving_s SMALLINT UNSIGNED NOT NULL DEFAULT 5,
  ADD COLUMN IF NOT EXISTS tracking_interval_idle_s   SMALLINT UNSIGNED NOT NULL DEFAULT 15,
  ADD COLUMN IF NOT EXISTS tracking_stale_s           SMALLINT UNSIGNED NOT NULL DEFAULT 30,
  ADD COLUMN IF NOT EXISTS tracking_lost_s            SMALLINT UNSIGNED NOT NULL DEFAULT 120,
  ADD COLUMN IF NOT EXISTS tracking_good_accuracy_m   SMALLINT UNSIGNED NOT NULL DEFAULT 30,
  ADD COLUMN IF NOT EXISTS tracking_max_accuracy_m    SMALLINT UNSIGNED NOT NULL DEFAULT 100,
  ADD COLUMN IF NOT EXISTS tracking_max_speed_mps     DECIMAL(4,1)      NOT NULL DEFAULT 15.0,
  ADD COLUMN IF NOT EXISTS location_retention_days    SMALLINT UNSIGNED NOT NULL DEFAULT 7,
  ADD COLUMN IF NOT EXISTS chat_retention_days        SMALLINT UNSIGNED NOT NULL DEFAULT 30;

-- One row per current canteen, linked to its cafeteria, so riders' pickups have
-- a place. No coordinates here: they come only from verified data.
INSERT IGNORE INTO campus_locations (id, name, kind, x, y, vendor_id, show_on_map, sort_order, match_priority, place_key)
SELECT CONCAT('c_', v.id), v.name, 'cafeteria', 0, 0, v.id, FALSE, 200, 200,
       CASE v.id WHEN 'v_open' THEN 'open-canteen' WHEN 'v_raahula' THEN 'rahula-canteen'
                 WHEN 'v_aluth' THEN 'kale-kade-canteen' WHEN 'v_gym' THEN 'gym-canteen'
                 WHEN 'v_sky' THEN 'sky-cafe' WHEN 'v_walla' THEN 'wala-canteen'
                 WHEN 'v_suziko' THEN 'suziko' WHEN 'v_green' THEN 'green-canteen'
                 WHEN 'v_grind' THEN 'grind-cafe' WHEN 'v_hela' THEN 'hela-bojuna' END
FROM vendors v
WHERE v.id IN ('v_open','v_raahula','v_aluth','v_gym','v_sky','v_walla','v_suziko','v_green','v_grind','v_hela');
