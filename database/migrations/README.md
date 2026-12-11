# Migrations

Numbered changes applied in order by `backend/migrate.py`, which records each
one in the `schema_migrations` table so it runs only once. A fresh install is
`schema.sql`, then `seed.sql`, then `python migrate.py`.

```bash
cd backend
mysqldump -h 127.0.0.1 -P 3307 -u root -p j_eats > j_eats_backup.sql   # back up first
python migrate.py --status   # applied / failed / pending, changes nothing
python migrate.py            # apply pending migrations
```

| File | What it does |
| --- | --- |
| `001_menu_tags_featured_rider_online.sql` | Adds `menu_items.tag`, `menu_items.featured` and `users.is_online`. Only adds columns. |
| `002_demo_menu_tags.sql` | Fills `tag` / `featured` for the 9 seeded demo menu items, only where `tag` is still empty. (Was `001_optional_demo_tags.sql`; renumbered so no two files share a number.) |
| `003_campus_locations.sql` | Creates `campus_locations` and adds the campus map pins the frontend used to hardcode. |
| `004_accounts_email_security.sql` | Adds `users.email_verified_at` (existing accounts are marked confirmed) and `users.token_version`, and creates `email_outbox`, `email_verifications`, `password_resets` and `auth_rate_limits`. Only adds; changes no existing values except filling the new column. |
| `005_orders_inventory_queue.sql` | Adds who made each order status change (`order_status_history.actor_id`, `actor_role`), pickup tokens and handover codes on `orders`, rider job timestamps, low-stock threshold, daily opening stock and `auto_hidden` on `menu_items`, background job timings on `platform_settings`, and creates `inventory_movements`. Only adds. |
| `006_money_ledger_payments.sql` | Creates the money ledger `financial_transactions` (with opening rows for every wallet and stall balance, and the old `ledger_entries` copied in as legacy rows), `finance_accounts` (cafeteria and platform balances), `vendor_settlements`, `payout_requests`, `promo_codes` (FIRSTBITE and CAMPUSCREW) and `payments`; adds `vendors.commission_rate` (10%) and `orders.commission_rate`, `orders.settled_at`. Only adds. |
| `007_customer_preferences_ratings.sql` | Creates `dietary_tags` (9 labels), `menu_item_tags` (with labels for the 9 demo items), `customer_preferences`, `saved_addresses` and `service_ratings`; adds a unique key on `reviews (order_id, item_id)` after unlinking any older duplicate reviews from their order; adds `stalls.active`, `ends_on`, `created_at`, `updated_at`. Only adds, apart from that unlinking. |
| `008_notifications_preferences.sql` | Adds `notifications.type` and `notifications.category` (older rows get a category from their title), `notification_reads.dismissed_at`, and creates `notification_preferences` (per user, category and channel: in-app or email). Only adds, apart from filling the new category column. |
| `009_analytics_courier_performance.sql` | Creates `job_offers` (each rider's accept, decline or release of a job; older accepts and declines are copied in), adds `waste` to `inventory_movements.reason`, adds `platform_settings.delivery_target_minutes` (30), and adds indexes for the dashboards on `orders`, `order_status_history`, `courier_jobs`, `users`, `reviews` and `service_ratings`. Only adds, apart from copying the older answers. |
| `010_assistant.sql` | Joe, the AI assistant: creates `ai_conversations`, `ai_messages`, `ai_feedback`, `ai_user_state` (privacy notice acceptance, one-request-at-a-time lease), `ai_usage_counters` (limits), `ai_requests` (usage metrics, no message text) and `ai_settings` (admin on/off switch, one row). Only adds. |
| `011_customer_faculty.sql` | Adds `users.faculty` (a faculty code such as `applied-sciences`, required at registration only for Customer → Student) and an index on `users (role, customer_sub_role, faculty)`. Existing students stay `NULL` (shown to admins as "Faculty not set"). Only adds. |
| `012_campus_events.sql` | Campus Events: creates `campus_events` (student-registered stalls and movie screenings, both in one table with `event_type`; status pending / approved / rejected / cancelled / completed; who reviewed it and when; optional 3:4 image path), `campus_event_history` (audit trail of every status change) and `campus_event_notifications` (one row per email sent, so none is sent twice). Only adds; the fundraising `stalls` table is untouched. |
| `013_finance_foundations.sql` | Money foundations: adds `orders.money_model` (every existing order is `v1`, today's settlement), `platform_settings.commission_enabled` (FALSE: new orders carry a 0% commission snapshot; older orders keep theirs; `vendors.commission_rate` is not touched), creates `journal_entries` (one row per money event with a unique idempotency key) and adds `financial_transactions.journal_id`. Only adds; changes no balance, ledger row or snapshot. |
| `014_cafeteria_opening_hours.sql` | Adds `vendors.opens_at` ("6:00 AM" for every cafeteria) and makes "8:00 PM" the closing-time default for new cafeterias. Existing closing times are left as they are; the API treats any later than 8:00 PM as 8:00 PM. Only adds; touches no money table. |
| `015_rider_cash_fee_cafeteria_promos.sql` | Rider fee paid in cash and cafeteria-funded promos: adds `platform_settings.weather_mode` (normal), `orders.rider_fee_hold_until` (wallet guarantee window), `promo_codes.vendor_id` (old J Eats codes keep NULL and stop working at checkout) and creates `rider_fee_claims` (riders' unpaid-fee reports). Only adds; no balance or existing value changes. |
| `016_cancellation_settlement.sql` | Cancellation rules and cash delivery paid at the cafeteria counter: adds `payments.vendor_id`, `receipt_ref` (unique per cafeteria), `verified_by`, `verified_at` and the `cafeteria` provider, `refund_pending` payment status, the ledger kinds `cancel_retention` and `rider_compensation`, and creates `cancellation_settlements` (one row per cancelled order: stage, fault, the 50% split, rider compensation) and `refunds` (source online, wallet or cafeteria_direct, and status). Only adds; no balance or existing value changes. |
| `017_delivery_pricing_problems.sql` | Creates `delivery_fee_rates` (normal and rainy fee per customer category, seeded 20/30, 50/60, 10/30; admins edit them), `pricing_changes` (every rate change and weather switch: admin, old, new, time; seeded with the starting rates), adds the fee parts to `orders` (`fee_category`, `fee_weather`, `fee_normal`, `fee_rain_surcharge`; older orders keep NULL), creates `delivery_problems` (riders' reports; no money) and allows rider fees up to Rs. 100 in `cancellation_settlements`. Seeds only the two new pricing tables; no money table is written. |

Naming: `NNN_short_description.sql` (three digits, lowercase, underscores), next
free number. Never edit or delete a file once it has been applied; add a new one.
Full rules are in `backend/README.md` under "Database migrations".
