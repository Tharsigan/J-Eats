-- =============================================================
-- Migration 008: notifications (roadmap Phase 5).
--
-- notifications.type / category
--                       what a notification is about. `type` is the exact
--                       event (order_update, payout_approved, ...);
--                       `category` groups types for the on/off switches
--                       (account, orders, payments, payouts, deliveries,
--                       kitchen, announcements, admin, general).
--                       Older rows get a category from their title.
-- notification_reads.dismissed_at
--                       a user removed a role-wide broadcast from their
--                       list. (Their own notifications are deleted.)
-- notification_preferences
--                       a user's switch per category and channel
--                       (in_app, email). No row means the default.
--
-- Only adds tables and columns, and fills the new category column.
-- Safe to run again.
-- =============================================================

ALTER TABLE notifications
  ADD COLUMN IF NOT EXISTS type     VARCHAR(40) NULL AFTER role,
  ADD COLUMN IF NOT EXISTS category VARCHAR(20) NOT NULL DEFAULT 'general' AFTER type;

ALTER TABLE notifications
  ADD INDEX IF NOT EXISTS idx_notifications_category (category);

-- Older rows: work out a category from the title the API wrote.
UPDATE notifications SET category = CASE
    WHEN title IN ('Account approved', 'Verification rejected') THEN 'account'
    WHEN title LIKE 'New % application' OR title = 'Applications awaiting review' OR title LIKE 'Card refund to send%' OR title LIKE 'Handover locked%'
      OR title = 'Rider payout request' THEN 'admin'
    WHEN title IN ('Payout credited', 'Payout approved', 'Payout not approved', 'Payment sent', 'Commission updated')
      THEN 'payouts'
    WHEN title IN ('Wallet topped up', 'Top-up not completed', 'Payment received', 'Payment not completed',
                   'Finish paying by card') THEN 'payments'
    WHEN title LIKE 'New delivery job%' OR title LIKE 'Delivery job available%' OR title LIKE 'Job released%'
      THEN 'deliveries'
    WHEN title LIKE 'Delivery rated%' OR title LIKE 'Cleanliness rated%' OR title LIKE 'New %review' THEN 'reviews'
    WHEN title LIKE 'New order%' OR title LIKE 'New pre-order%' OR title LIKE 'Low stock%' OR title LIKE 'Sold out%'
      OR title LIKE 'Rider for %' OR title LIKE '% cancelled automatically' OR title LIKE '% due at %'
      OR (title LIKE 'Order % updated') OR title LIKE 'Order % rescheduled' THEN 'kitchen'
    WHEN title LIKE '% queue update' OR title IN ('Ordering is open', 'Ordering paused') THEN 'announcements'
    WHEN title LIKE 'Order %' OR title LIKE 'Pre-order %' OR title LIKE 'Rider assigned%' OR title LIKE 'On the way%'
      OR title LIKE 'Delivered%' OR title LIKE 'Finding a new rider%' THEN 'orders'
    ELSE 'general'
  END
WHERE type IS NULL AND category = 'general';

-- The same order titles were sent to cafeterias about their kitchen.
UPDATE notifications n JOIN users u ON u.id = n.user_id
SET n.category = 'kitchen'
WHERE n.type IS NULL AND n.category = 'orders' AND u.role = 'cafeteria';

ALTER TABLE notification_reads
  ADD COLUMN IF NOT EXISTS dismissed_at DATETIME NULL AFTER read_at;

CREATE TABLE IF NOT EXISTS notification_preferences (
  user_id     VARCHAR(36)  NOT NULL,
  category    VARCHAR(20)  NOT NULL,
  channel     ENUM('in_app', 'email') NOT NULL,
  enabled     BOOLEAN      NOT NULL,
  updated_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, category, channel),
  CONSTRAINT fk_notification_prefs_user FOREIGN KEY (user_id) REFERENCES users (id)
    ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
