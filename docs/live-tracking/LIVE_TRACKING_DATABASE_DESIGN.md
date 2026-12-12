# J-Eats live tracking: database design

Version 1.0, 12 Dec 2026 · Baseline `main` at `a4e8013` · Companion to `LIVE_TRACKING_FINAL_SPEC.md`

## 1. Rules

- MariaDB/MySQL, InnoDB, `utf8mb4_unicode_ci`, times in UTC (`utcnow()` naive UTC, as today).
- **Migrations start at 021.** `001`–`020` are never edited (`020_worker_heartbeats.sql` came with Phase 0) (`migrate.py` stores checksums). The runner is **forward-only**: there are no down migrations, so every migration is additive and safe to re-run (`IF NOT EXISTS`), and code checks `has_column()` / table existence until applied, as existing code does.
- **No money table is altered**: `payments`, `ledger_entries`, `wallets`, `wallet_transactions`, `refunds`, `cancellation_settlements`, `rider_fee_claims`, `payout_requests` and `finance_*` are untouched. No new table has a foreign key into them.
- Existing tables touched (additive columns only): `campus_locations`, `orders`, `courier_jobs`, `users`, `platform_settings`.
- Each migration gets a test in `backend/tests/test_migration_0NN.py` (pattern exists: `test_migration_018.py`): applies on a database at the previous number, re-runs as a no-op, leaves existing rows intact.

## 2. Existing tables involved [CONFIRMED]

| Table | Key facts |
|---|---|
| `orders` | `id VARCHAR(12)` (e.g. JE-1045), `customer_id`, `vendor_id`, `courier_id`, `status` enum, `fulfillment`, `payment_*`, `destination VARCHAR(160)`, `handover_code CHAR(4)` (005), `money_model` (013+) |
| `courier_jobs` | `id VARCHAR(36)`, `order_id` **UNIQUE**, `courier_id`, `status ENUM('open','accepted','picked','delivered','cancelled')`, `distance_m`, `accepted_at`, `picked_at`, `completed_at`, `handover_attempts` |
| `job_offers` (009) | `response ENUM('accepted','declined','released')` |
| `job_declines` | `(job_id, courier_id)` |
| `order_status_history` | One row per status change with actor and time (gives `ready_at`) |
| `users` | `phone VARCHAR(20) NULL`, `verification_status`, `status`, `is_online`, `token_version` |
| `campus_locations` (003) | `id VARCHAR(40)`, `name`, `kind ENUM('cafeteria','pickup')`, `x`, `y` (0–100), `vendor_id`, `aliases`, `show_on_map`, `sort_order`, `match_priority`, `active` |
| `saved_addresses` (007) | `campus_location_id` FK → `campus_locations` (`ON DELETE SET NULL`) |
| `notifications`, `notification_reads`, `notification_preferences` | Used for chat and tracking notifications through new types |
| `platform_settings` | Single-row settings used by `settings(tx)` |

## 3. Migration sequence

| # | File | Purpose | Phase |
|---|---|---|---|
| 021 | `021_campus_geo.sql` | Coordinates and entrances for campus places, drop-off points, geography settings | 2 |
| 022 | `022_delivery_tracking.sql` | Structured drop-off on orders, real job distance, tracking sessions and points, customer location sharing | 3 (tables used from Phase 4) |
| 023 | `023_rider_contact.sql` | Phone verification time, vehicle mode, consent version, dispatch settings | 3 |
| 024 | `024_order_messages.sql` | Chat messages and read pointers | 6 |
| 025 | `025_location_shares.sql` | **Postponed** (third-party links, D-12) | Later, if approved |

### 3.1 Migration 021: campus geography

```sql
ALTER TABLE campus_locations
  ADD COLUMN IF NOT EXISTS lat            DECIMAL(9,6) NULL,
  ADD COLUMN IF NOT EXISTS lng            DECIMAL(9,6) NULL,
  ADD COLUMN IF NOT EXISTS entrance_lat   DECIMAL(9,6) NULL,   -- customer-facing entrance / handover node
  ADD COLUMN IF NOT EXISTS entrance_lng   DECIMAL(9,6) NULL,
  ADD COLUMN IF NOT EXISTS place_key      VARCHAR(60)  NULL,   -- places.ts id, e.g. 'rahula-canteen'
  ADD COLUMN IF NOT EXISTS is_dropoff     BOOLEAN      NOT NULL DEFAULT FALSE,
  ADD COLUMN IF NOT EXISTS geofence_m     SMALLINT UNSIGNED NOT NULL DEFAULT 40,
  ADD COLUMN IF NOT EXISTS geo_source     ENUM('surveyed','osm') NULL,
  ADD COLUMN IF NOT EXISTS geo_updated_by VARCHAR(36)  NULL,
  ADD COLUMN IF NOT EXISTS geo_updated_at DATETIME     NULL,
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

-- Rows: INSERT IGNORE the 10 current canteens (kind 'cafeteria', vendor_id v_open, v_raahula, v_aluth,
-- v_gym, v_sky, v_walla, v_suziko, v_green, v_grind, v_hela; place_key from places.ts) and the approved
-- drop-off points (kind 'pickup', is_dropoff TRUE). Coordinates come ONLY from the Phase 1 survey file;
-- rows without surveyed coordinates are inserted with lat/lng NULL and are not offered for drop-off or routing.
```

Notes:
- `x`/`y` stay for the mock-mode schematic (`CampusRoute.tsx`).
- Locations are deactivated (`active = FALSE`), never deleted (FKs from `saved_addresses` and `orders`).
- The path network and campus polygon are **files**, not tables: `backend/data/campus_paths.geojson`, `backend/data/campus_boundary.geojson`, `backend/data/campus_restricted.geojson`, `backend/data/campus_gates.json` (versioned in git, reviewed like code, loaded at startup).

### 3.2 Migration 022: drop-off, job distance, tracking

```sql
ALTER TABLE orders
  ADD COLUMN IF NOT EXISTS drop_location_id VARCHAR(40)  NULL,
  ADD COLUMN IF NOT EXISTS drop_lat         DECIMAL(9,6) NULL,   -- snapped handover point (pin or list)
  ADD COLUMN IF NOT EXISTS drop_lng         DECIMAL(9,6) NULL,
  ADD COLUMN IF NOT EXISTS drop_note        VARCHAR(255) NULL,   -- for the rider only, not the cafeteria
  ADD CONSTRAINT fk_orders_drop_location FOREIGN KEY (drop_location_id)
      REFERENCES campus_locations (id) ON DELETE SET NULL ON UPDATE CASCADE;

ALTER TABLE courier_jobs
  ADD COLUMN IF NOT EXISTS route_distance_m INT NULL;  -- canteen → drop-off; distance_m kept for old rows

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
  -- latest fix shown to viewers (NULL when off campus, low accuracy or ended)
  last_lat DECIMAL(9,6) NULL, last_lng DECIMAL(9,6) NULL,
  last_accuracy_m SMALLINT UNSIGNED NULL, last_heading SMALLINT NULL, last_speed_mps DECIMAL(5,2) NULL,
  last_fix_at        DATETIME(3) NULL,     -- corrected device time of the last accepted fix
  last_received_at   DATETIME(3) NULL,     -- SERVER time of the last post (freshness uses this)
  on_campus          BOOLEAN NOT NULL DEFAULT FALSE,
  -- validation state
  clock_offset_ms    INT NULL,
  anchor_lat DECIMAL(9,6) NULL, anchor_lng DECIMAL(9,6) NULL, anchor_accuracy_m SMALLINT UNSIGNED NULL,
  anchor_at          DATETIME(3) NULL,
  reanchor_count     SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  -- route and progress
  route_version      INT UNSIGNED NOT NULL DEFAULT 0,
  route_geojson      MEDIUMTEXT NULL,
  route_distance_m   INT NULL,
  remaining_m        INT NULL,
  eta_at             DATETIME NULL,
  arrived_pickup_at  DATETIME NULL,
  arrived_dropoff_at DATETIME NULL,
  travelled_m        INT UNSIGNED NOT NULL DEFAULT 0,
  flags              SET('low_accuracy','speed_jump','outside_campus','clock_skew','manual_arrival','late_fix') NOT NULL DEFAULT '',
  -- customer's own shared position (FR-LOC-5); visible to the current rider only
  cust_lat DECIMAL(9,6) NULL, cust_lng DECIMAL(9,6) NULL, cust_accuracy_m SMALLINT UNSIGNED NULL,
  cust_received_at   DATETIME(3) NULL,
  cust_shared_until  DATETIME NULL,
  seq                BIGINT UNSIGNED NOT NULL DEFAULT 0,   -- bumped on every viewer-visible change
  created_at         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_tracking_one_active_per_order (active_order_id),
  KEY idx_tracking_order (order_id, assignment_no),
  KEY idx_tracking_courier (courier_id, status),
  KEY idx_tracking_active_seq (status, seq),
  KEY idx_tracking_ended (ended_at),
  CONSTRAINT fk_tracking_order   FOREIGN KEY (order_id)   REFERENCES orders (id)       ON DELETE CASCADE,
  CONSTRAINT fk_tracking_job     FOREIGN KEY (job_id)     REFERENCES courier_jobs (id) ON DELETE CASCADE,
  CONSTRAINT fk_tracking_courier FOREIGN KEY (courier_id) REFERENCES users (id)        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS tracking_points (
  id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  session_id  VARCHAR(36) NOT NULL,
  lat DECIMAL(9,6) NOT NULL, lng DECIMAL(9,6) NOT NULL,     -- on-campus fixes only
  accuracy_m  SMALLINT UNSIGNED NULL,
  speed_mps   DECIMAL(5,2) NULL,
  heading     SMALLINT NULL,
  fix_at      DATETIME(3) NOT NULL,      -- corrected device time
  received_at DATETIME(3) NOT NULL,      -- server time
  stage       ENUM('to_pickup','at_pickup','to_dropoff','at_dropoff') NOT NULL,
  flags       SET('low_accuracy','speed_jump','clock_skew','late_fix') NOT NULL DEFAULT '',
  KEY idx_points_session (session_id, fix_at),
  KEY idx_points_received (received_at),
  CONSTRAINT fk_points_session FOREIGN KEY (session_id) REFERENCES tracking_sessions (id) ON DELETE CASCADE
) ENGINE=InnoDB;
```

Why the generated column: MariaDB has no partial unique index. `active_order_id` is the order id while the session isn't ended and NULL afterwards; NULLs don't collide in a unique index. So **at most one non-ended session per order**, while history of earlier assignments remains. There is deliberately **no** `UNIQUE(job_id, courier_id)`: that would block a rider re-accepting a job they lost.

[UNVERIFIED] MariaDB 10.11 (CI version) supports `STORED` generated columns in unique keys; confirm on the managed database version chosen for production (MySQL 8 also supports it).

### 3.3 Migration 023: rider contact, consent, dispatch settings

```sql
ALTER TABLE users
  ADD COLUMN IF NOT EXISTS phone_verified_at DATETIME NULL,       -- reserved for OTP (later)
  ADD COLUMN IF NOT EXISTS vehicle_mode ENUM('walk','bicycle','motorbike','other') NULL;

ALTER TABLE platform_settings
  ADD COLUMN IF NOT EXISTS require_rider_phone     BOOLEAN NOT NULL DEFAULT TRUE,
  ADD COLUMN IF NOT EXISTS job_open_status         ENUM('preparing','ready') NOT NULL DEFAULT 'preparing',
  ADD COLUMN IF NOT EXISTS no_rider_alert_minutes  SMALLINT UNSIGNED NOT NULL DEFAULT 10,
  ADD COLUMN IF NOT EXISTS tracking_consent_version VARCHAR(20) NOT NULL DEFAULT '2026-12-v1';
-- Backfill vehicle_mode for approved riders from verification_applications.extra (bicycle/walk/motorbike
-- text) where it matches; others stay NULL (ETA then uses the walking default).
```

`users.phone` stays `VARCHAR(20)` (E.164 is at most 16 characters). The application normalizes on every write. Existing values aren't rewritten by SQL; a read-only report lists riders to fix.

### 3.4 Migration 024: chat

```sql
CREATE TABLE IF NOT EXISTS order_messages (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,   -- also the SSE event id
  order_id      VARCHAR(12) NOT NULL,
  courier_id    VARCHAR(36) NULL,          -- the rider of the assignment this message belongs to
  assignment_no SMALLINT UNSIGNED NOT NULL DEFAULT 1,
  sender_id     VARCHAR(36) NULL,          -- NULL for system lines
  sender_role   ENUM('customer','courier','system') NOT NULL,
  kind          ENUM('text','quick','system') NOT NULL DEFAULT 'text',
  body          VARCHAR(500) NULL,         -- NULL after retention purge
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
  CONSTRAINT fk_reads_order FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE CASCADE,
  CONSTRAINT fk_reads_user  FOREIGN KEY (user_id)  REFERENCES users (id)  ON DELETE CASCADE
) ENGINE=InnoDB;
```

Read pointer updates use `last_read_id = GREATEST(last_read_id, %s)` so it never moves backwards. Unread = messages in the reader's visible set with `id > last_read_id` and `sender_id <> me`.

## 4. Relationships

```
users 1─* orders(customer_id)      orders 1─1 courier_jobs (uq_jobs_order)
courier_jobs 1─* tracking_sessions (one non-ended per order via active_order_id)
tracking_sessions 1─* tracking_points
orders *─1 campus_locations (drop_location_id)     campus_locations *─1 vendors
orders 1─* order_messages (each tagged with courier_id + assignment_no)
orders 1─* order_message_reads *─1 users
```

## 5. Transactions

| Operation | Locks | Notes |
|---|---|---|
| Accept job | Rider row → order → job (existing, `courier.py`) | Unchanged plus phone check |
| Start session | Job (no order lock): verify `courier_id = me AND status IN ('accepted','picked')`; insert session. A duplicate-key error on `uq_tracking_one_active_per_order` means one is already active → return it (idempotent) | |
| Location post | **No order lock.** Conditional `UPDATE tracking_sessions … WHERE id=? AND status='active' AND courier_id=? AND (last_fix_at IS NULL OR last_fix_at < ?)`; optional `INSERT tracking_points` | One short transaction |
| Pickup / deliver / cancel | Existing order → job locks inside `change_status`; tracking hook updates stage or ends the session in the same transaction | Route recompute after commit |
| Reopen / release | Existing order → job locks; end session (`job_lost`), clear `cust_*` | Same transaction |
| Chat send | Insert only (participant check reads order + job) | De-dup by unique key |
| Read pointer | Upsert with `GREATEST` | |

## 6. Retention (run by `background.py`, batched `DELETE … LIMIT 1000` loops)

| Data | Kept | Then |
|---|---|---|
| `tracking_sessions.last_*`, `anchor_*`, `cust_*` | Until the session ends (`cust_*` also until `cust_shared_until`) | Set NULL |
| `tracking_points` | `location_retention_days` (7) after the session ends | Deleted |
| `tracking_sessions` summary row | With the order | Kept (stages, times, `travelled_m`, flags; no coordinates) |
| `order_messages.body` | `chat_retention_days` (30) after delivery/cancel | NULL + `purged_at` |
| `order_message_reads` | With the order | Kept |
| Database backups | ≤ 14 days (hosting setting) | Documented in the privacy notice |

## 7. Indexes used by the stream hub

`idx_tracking_active_seq (status, seq)`: the hub runs `SELECT order_id, seq FROM tracking_sessions WHERE status IN ('active','paused') AND seq > ?` once a second. `idx_messages_order (order_id, id)`: `SELECT order_id, MAX(id) FROM order_messages WHERE id > ? GROUP BY order_id` (bounded by the last seen id).

## 8. What doesn't change

Order and job status enums; `TRANSITIONS`; `handover_code`; all finance and settlement tables and code paths; `notifications` schema (new `type` values only, mapped to a new "Delivery chat" category in `notifier.TYPES`); `saved_addresses` schema.
