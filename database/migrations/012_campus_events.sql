-- =============================================================
-- Migration 012: Campus Events (student-registered stalls and movies).
--
-- campus_events               one row per registration, for both event
--                             types (event_type 'stall' or 'movie'). The
--                             student is linked by user_id; their name,
--                             student ID and email are always read from
--                             users, never typed into the form.
--   reference                 unique public number, e.g. STL-7F3A2C
--   starts_at / ends_at       campus local time (Asia/Colombo), the time
--                             students pick; the API enforces
--                             starts_at >= now + 24 hours.
--   status                    pending -> approved / rejected; pending or
--                             approved -> cancelled; approved -> completed
--                             once ends_at has passed.
--   cancel_requested_at       a student asked to cancel an approved event;
--                             an admin confirms or declines it.
--   image_path                optional 3:4 image (events/<hex>.<ext>) kept in
--                             UPLOAD_FOLDER, served only through the API.
--
-- campus_event_history        audit trail: every status change with who
--                             made it and why.
--
-- campus_event_notifications  one row per (event, kind) of email sent, so
--                             the same email is never queued twice.
--
-- The fundraising `stalls` table (wallet donations) is untouched.
-- Only adds tables. Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS campus_events (
  id                   VARCHAR(36)   NOT NULL,
  reference            VARCHAR(16)   NOT NULL,
  event_type           ENUM('stall','movie') NOT NULL,
  user_id              VARCHAR(36)   NOT NULL,
  faculty              VARCHAR(40)   NOT NULL,
  organizer_type       ENUM('individual','club') NOT NULL,
  club_name            VARCHAR(120)  NULL,
  title                VARCHAR(120)  NOT NULL,
  description          VARCHAR(1000) NULL,
  purpose              VARCHAR(500)  NOT NULL,
  location             VARCHAR(160)  NOT NULL,
  starts_at            DATETIME      NOT NULL,
  ends_at              DATETIME      NOT NULL,
  image_path           VARCHAR(80)   NULL,
  status               ENUM('pending','approved','rejected','cancelled','completed') NOT NULL DEFAULT 'pending',
  declared_at          DATETIME      NOT NULL,
  reviewed_by          VARCHAR(36)   NULL,
  reviewed_at          DATETIME      NULL,
  rejection_reason     VARCHAR(500)  NULL,
  cancel_requested_at  DATETIME      NULL,
  cancel_reason        VARCHAR(500)  NULL,
  cancelled_by         VARCHAR(36)   NULL,
  cancelled_at         DATETIME      NULL,
  completed_at         DATETIME      NULL,
  created_at           DATETIME      NOT NULL,
  updated_at           DATETIME      NOT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_campus_events_reference (reference),
  KEY idx_campus_events_public (status, event_type, starts_at),
  KEY idx_campus_events_user (user_id, created_at),
  KEY idx_campus_events_location (location, starts_at),
  CONSTRAINT fk_campus_events_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_campus_events_reviewer FOREIGN KEY (reviewed_by) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_campus_events_canceller FOREIGN KEY (cancelled_by) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_campus_events_times CHECK (ends_at > starts_at),
  CONSTRAINT chk_campus_events_club CHECK (organizer_type = 'individual' OR club_name IS NOT NULL)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS campus_event_history (
  id           BIGINT        NOT NULL AUTO_INCREMENT,
  event_id     VARCHAR(36)   NOT NULL,
  action       ENUM('submitted','approved','rejected','cancelled','cancel_requested','cancel_declined','completed') NOT NULL,
  from_status  VARCHAR(16)   NULL,
  to_status    VARCHAR(16)   NOT NULL,
  actor_id     VARCHAR(36)   NULL,
  actor_role   VARCHAR(16)   NOT NULL,
  note         VARCHAR(500)  NULL,
  created_at   DATETIME      NOT NULL,
  PRIMARY KEY (id),
  KEY idx_campus_event_history_event (event_id, id),
  CONSTRAINT fk_campus_event_history_event FOREIGN KEY (event_id) REFERENCES campus_events (id)
    ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT fk_campus_event_history_actor FOREIGN KEY (actor_id) REFERENCES users (id)
    ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS campus_event_notifications (
  event_id    VARCHAR(36)  NOT NULL,
  kind        VARCHAR(40)  NOT NULL,
  created_at  DATETIME     NOT NULL,
  PRIMARY KEY (event_id, kind),
  CONSTRAINT fk_campus_event_notifications_event FOREIGN KEY (event_id) REFERENCES campus_events (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
