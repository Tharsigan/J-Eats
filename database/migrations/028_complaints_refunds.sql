-- =============================================================
-- Migration 028: customer complaints and complaint refunds
-- (backend/complaints.py; owner's decision, 13 Dec 2026: an admin may
-- refund a delivered order's food to the customer's wallet, taken from
-- the cafeteria's J Eats balance, when the admin finds the cafeteria at
-- fault, never more than was paid for the food less earlier refunds).
--
-- complaints           one per problem a customer reports on their own
--                      order: category, description, status (open ->
--                      investigating -> resolved / rejected), the admin's
--                      reply, who was at fault, the refund asked for and
--                      the refund given. open_order_id (stored generated,
--                      UNIQUE) allows one unresolved complaint per order.
-- complaint_events     the history: created, status changes, admin and
--                      customer messages, evidence, refunds.
-- complaint_evidence   photos or PDFs the customer attaches (stored
--                      privately, like verification documents).
-- refunds.kind         'cancellation' (every existing row) or 'complaint';
--                      refunds.complaint_id. The one-refund-per-order-and-
--                      source key now also includes kind, so a complaint
--                      refund can sit beside a cancellation refund.
-- New ledger kind: complaint_refund (wallet credit, cafeteria debit).
--
-- Only adds (and widens one unique key). No balance or ledger row changes.
-- =============================================================

CREATE TABLE IF NOT EXISTS complaints (
  id               VARCHAR(36)   NOT NULL PRIMARY KEY,
  seq              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id         VARCHAR(12)   NOT NULL,
  customer_id      VARCHAR(36)   NOT NULL,
  vendor_id        VARCHAR(36)   NOT NULL,
  courier_id       VARCHAR(36)   NULL,
  category         ENUM('missing_item','wrong_item','food_quality','late_delivery','rider_conduct',
                        'refund_issue','payment_issue','other') NOT NULL,
  description      TEXT          NOT NULL,
  status           ENUM('open','investigating','resolved','rejected') NOT NULL DEFAULT 'open',
  requested_amount DECIMAL(10,2) NULL,
  fault            ENUM('cafeteria','rider','customer','none') NULL,
  admin_response   TEXT          NULL,
  refund_id        VARCHAR(36)   NULL,
  refund_amount    DECIMAL(10,2) NOT NULL DEFAULT 0.00,
  assigned_to      VARCHAR(36)   NULL,
  created_at       DATETIME      NOT NULL,
  updated_at       DATETIME      NOT NULL,
  resolved_at      DATETIME      NULL,
  resolved_by      VARCHAR(36)   NULL,
  open_order_id    VARCHAR(12) AS (IF(status IN ('open','investigating'), order_id, NULL)) STORED,
  UNIQUE KEY uq_complaints_seq (seq),
  UNIQUE KEY uq_complaints_one_open (open_order_id),
  KEY idx_complaints_status (status, created_at),
  KEY idx_complaints_customer (customer_id, created_at),
  KEY idx_complaints_order (order_id),
  KEY idx_complaints_vendor (vendor_id, created_at),
  CONSTRAINT fk_complaints_order FOREIGN KEY (order_id) REFERENCES orders (id) ON DELETE RESTRICT,  -- no ON UPDATE CASCADE: open_order_id is generated from it
  CONSTRAINT fk_complaints_customer FOREIGN KEY (customer_id) REFERENCES users (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_complaints_vendor FOREIGN KEY (vendor_id) REFERENCES vendors (id) ON DELETE RESTRICT ON UPDATE CASCADE,
  CONSTRAINT fk_complaints_courier FOREIGN KEY (courier_id) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT fk_complaints_admin FOREIGN KEY (resolved_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE,
  CONSTRAINT chk_complaints_amounts CHECK (refund_amount >= 0 AND (requested_amount IS NULL OR requested_amount > 0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS complaint_events (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  complaint_id  VARCHAR(36)  NOT NULL,
  actor_id      VARCHAR(36)  NULL,
  actor_role    VARCHAR(20)  NOT NULL,
  kind          ENUM('created','status','message','evidence','refund') NOT NULL,
  status        VARCHAR(20)  NULL,
  body          TEXT         NULL,
  internal      BOOLEAN      NOT NULL DEFAULT FALSE,
  created_at    DATETIME     NOT NULL,
  KEY idx_complaint_events (complaint_id, id),
  CONSTRAINT fk_complaint_events FOREIGN KEY (complaint_id) REFERENCES complaints (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS complaint_evidence (
  id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  complaint_id  VARCHAR(36)  NOT NULL,
  uploaded_by   VARCHAR(36)  NOT NULL,
  file_path     VARCHAR(120) NOT NULL,
  file_name     VARCHAR(160) NOT NULL,
  created_at    DATETIME     NOT NULL,
  KEY idx_complaint_evidence (complaint_id),
  CONSTRAINT fk_complaint_evidence FOREIGN KEY (complaint_id) REFERENCES complaints (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

ALTER TABLE refunds
  ADD COLUMN IF NOT EXISTS kind ENUM('cancellation','complaint') NOT NULL DEFAULT 'cancellation',
  ADD COLUMN IF NOT EXISTS complaint_id VARCHAR(36) NULL,
  ADD UNIQUE KEY IF NOT EXISTS uq_refunds_order_source_kind (order_id, source, kind),
  ADD UNIQUE KEY IF NOT EXISTS uq_refunds_complaint (complaint_id);

ALTER TABLE refunds DROP INDEX IF EXISTS uq_refunds_order_source;

ALTER TABLE financial_transactions
  MODIFY COLUMN kind ENUM('opening','sale','cash_sale','payment','refund','topup','rider_earning','withdrawal',
                          'donation','vendor_earning','platform_fee','settlement','legacy',
                          'cancel_retention','rider_compensation','complaint_refund') NOT NULL;
