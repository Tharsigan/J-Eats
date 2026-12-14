-- =============================================================
-- Migration 036: structured security audit events (Campus Shield, phase D).
--
-- security_audit_events   append-only log of security-relevant actions
--   (auth, MFA, admin money/order overrides, handover lockouts, settings).
--   Operational messages stay in system_logs. This table is for the future
--   Admin Security Centre (Phase F): filterable by actor, action, target,
--   outcome.
--
-- Append-only enforcement (Phase D):
--   * Application code only INSERTs via security_audit.record / record_standalone.
--   * There are no HTTP update/delete endpoints for this table.
--   * migrate.py does not support TRIGGER / DELIMITER blocks, so database
--     triggers are not used here. Production may additionally REVOKE UPDATE,
--     DELETE on this table from the app DB user (optional hardening).
--
-- No secrets, emails, phones, OTPs, PINs or card data belong in meta_json.
-- actor_id is users.id when known; anonymous events leave it NULL.
-- Foreign keys are intentionally omitted so deleting a user does not erase
-- their audit history.
--
-- Only adds. Safe to run again.
-- =============================================================

CREATE TABLE IF NOT EXISTS security_audit_events (
  id            VARCHAR(36)  NOT NULL,
  occurred_at   DATETIME(3)  NOT NULL,
  actor_type    ENUM('user','system','anonymous') NOT NULL DEFAULT 'anonymous',
  actor_id      VARCHAR(36)  NULL,
  actor_role    VARCHAR(32)  NULL,
  action        VARCHAR(64)  NOT NULL,
  target_type   VARCHAR(32)  NULL,
  target_id     VARCHAR(64)  NULL,
  outcome       ENUM('success','failure','denied','rate_limited') NOT NULL,
  reason_code   VARCHAR(64)  NULL,
  request_id    VARCHAR(64)  NULL,
  session_id    VARCHAR(36)  NULL,
  ip_address    VARCHAR(45)  NULL,
  meta_json     JSON         NULL,
  PRIMARY KEY (id),
  KEY idx_sae_occurred (occurred_at),
  KEY idx_sae_action_time (action, occurred_at),
  KEY idx_sae_actor_time (actor_id, occurred_at),
  KEY idx_sae_target_time (target_type, target_id, occurred_at),
  KEY idx_sae_outcome_time (outcome, occurred_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
