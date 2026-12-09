# J Eats database (MySQL)

| File | Purpose |
| --- | --- |
| `schema.sql` | Creates the `j_eats` database and all 20 tables (drops and recreates them if they exist) |
| `seed.sql` | Demo data matching the frontend mock data: vendors, menu, users, applications, sample orders, wallets, ledger, reviews, stalls, settings |

## Load it

```bash
mysql -h 127.0.0.1 -P 3307 -u root -p < database/schema.sql
mysql -h 127.0.0.1 -P 3307 -u root -p j_eats < database/seed.sql
cd backend && python migrate.py     # applies database/migrations/
```

Works on MariaDB 10.5+ (the migrations use MariaDB's `ADD COLUMN IF NOT EXISTS`).

## Demo logins

Every seeded account uses the password **`demo123`**. Hashes are Werkzeug PBKDF2, so Flask can check them with:

```python
from werkzeug.security import check_password_hash, generate_password_hash

check_password_hash(user["password_hash"], password)   # login
generate_password_hash(password)                         # registration
```

Emails are the same as the frontend demo, e.g. `mira.demo@example.edu` (customer),
`canteen@sjp.ac.lk` (cafeteria), `ari@sjp.ac.lk` (rider), `admin@jeats.lk` (admin).

## Tables

| Group | Tables |
| --- | --- |
| Accounts | `users`, `verification_applications`, `verification_documents` |
| Menu | `vendors`, `menu_items` |
| Orders | `orders`, `order_lines`, `order_status_history` |
| Delivery | `courier_jobs`, `job_declines` |
| Money | `wallets`, `wallet_transactions`, `ledger_entries` |
| Feedback | `reviews`, `favourites` |
| Notifications & logs | `notifications`, `notification_reads`, `system_logs` |
| Other | `stalls`, `platform_settings` (single row, `id = 1`) |
| Added by migrations | `schema_migrations` (which migrations ran); `campus_locations` (003); `email_outbox`, `email_verifications`, `password_resets`, `auth_rate_limits` (004); `inventory_movements` (005); `financial_transactions`, `finance_accounts`, `vendor_settlements`, `payout_requests`, `promo_codes`, `payments` (006); `dietary_tags`, `menu_item_tags`, `customer_preferences`, `saved_addresses`, `service_ratings` (007); `notification_preferences` (008); `job_offers` (009). 40 tables in total after `python migrate.py`. |

## Notes for the Flask API

- Column names are `snake_case`; the frontend (`lib/types.ts`) uses `camelCase`
  (e.g. `customer_id` → `customerId`, `prep_min`/`prep_max` → `prepMinutes: [min, max]`).
- `notifications`: set `user_id` for one person, or leave it `NULL` and set `role` to broadcast
  to everyone in that role. `notification_reads` records who has read a broadcast.
- `reviews.author_name` stores the display name shown on the review (e.g. "Nethmi P.").
- Store prices and totals as `DECIMAL(10,2)`; `order_lines.unit_price` keeps the price at the time of ordering.
- Placing an order runs in one transaction: insert order + lines, move stock (`inventory_movements`),
  debit the wallet and write `financial_transactions`. `ledger_entries` is legacy and no longer written.
