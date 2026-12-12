-- =============================================================
-- Migration 020: worker heartbeats.
--
-- worker_heartbeats  one row per background worker ('background' for the
--                    order and stock jobs, 'mailer' for the email sender),
--                    written at the end of every pass. GET /api/health/live
--                    reads it to show whether the workers are really running.
--
-- In production the API runs under gunicorn, which never starts the worker
-- threads that `python app.py` starts. The workers must run as their own
-- processes (see the Procfile); this table is how we can tell that they do.
--
-- Only creates a new table. Touches no money table. Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS worker_heartbeats (
  name           VARCHAR(40)  NOT NULL,
  last_pass_at   DATETIME(3)  NOT NULL,
  pass_count     BIGINT UNSIGNED NOT NULL DEFAULT 0,
  host           VARCHAR(120) NULL,
  pid            INT UNSIGNED NULL,
  PRIMARY KEY (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
