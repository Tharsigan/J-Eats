# J Eats technical document

**System:** J Eats (Japura Eats), smart campus cafeteria system with peer-to-peer delivery
**Institution:** University of Sri Jayewardenepura
**Version described:** `main` after pull request #18 (29 November 2026)
**Related documents:** [Architecture diagram](architecture.md) · [Test report](test-report.md) · [Project report](project-report.md) · [Change log](../CHANGELOG.md) · [Backend README](../backend/README.md) (full endpoint table and operating notes)

This document describes how the system is built: the technologies, the
architecture, the database, the API, the main workflows and the
implementation decisions behind them. Everything here describes code that
exists in the repository. Features that were proposed but not built are
listed in [section 11](#11-not-built-yet-and-known-limitations).

---

## 1. Technology stack

| Layer | Technology | Version | Notes |
| --- | --- | --- | --- |
| Frontend framework | Next.js (App Router) | 16.4 | React framework; pages under `app/` |
| UI library | React | 19 | function components and hooks |
| Language (frontend) | TypeScript | 5.9 | strict types in `lib/types.ts` shared by every page |
| Styling | Tailwind CSS | 4.1 | light and dark themes (`next-themes`) |
| Client state | zustand | 5 | session, cart and notification stores |
| Icons | lucide-react | 0.544 | |
| Backend framework | Flask | 3.1 | REST API under `/api` |
| Language (backend) | Python | 3.11+ (CI uses 3.12) | |
| Database driver | PyMySQL | 1.1 | plain SQL with `%s` parameters, no ORM |
| Authentication | PyJWT (HS256) + Werkzeug PBKDF2 password hashes | 2.10 | |
| CORS | flask-cors | 6.0 | allows the frontend origin(s) only |
| Database | MariaDB (MySQL-compatible) | 10.5+ (tested on 10.11) | XAMPP's MySQL works for local development |
| DB administration | phpMyAdmin (XAMPP) | | used to import `schema.sql` and `seed.sql` |
| Payment gateway | PayHere (sandbox or live), or simulated | | `PAYMENT_GATEWAY` setting |
| Email | any SMTP server (e.g. Gmail with an App Password) | | optional; otherwise printed to the log |
| Testing | pytest 8.4, aiosmtpd (local SMTP server in tests) | | 401 tests |
| CI | GitHub Actions with a MariaDB 10.11 service | | `.github/workflows/backend-tests.yml` |

The proposal named React, Flask, MySQL, phpMyAdmin, JWT and Stripe. The
built system keeps all of these except Stripe, which was replaced by
PayHere because PayHere settles in Sri Lankan rupees with Sri Lankan cards.
React is used through Next.js, which adds routing and server rendering.

## 2. Architecture

![J Eats architecture](images/architecture.png)

The diagram source is [`architecture.svg`](architecture.svg); the
[architecture page](architecture.md) has the same picture plus request-flow
diagrams.

J Eats is a classic three-tier web application:

1. **Presentation tier: Next.js frontend.** One app with four role
   workspaces (`/customer`, `/courier`, `/cafeteria`, `/admin`) plus public
   pages (home, explore, login, register, email and password links).
   `proxy.ts` (Next.js 16's request proxy, formerly "middleware") checks the
   role cookie and sends people to their own workspace.
2. **Application tier: Flask REST API.** 123 routes in 15 blueprints under
   `/api`. Business rules live in plain Python modules (`order_flow.py`,
   `finance.py`, `inventory.py`, ...) that the routes call, so each rule
   has exactly one implementation.
3. **Data tier: MariaDB.** 40 InnoDB tables. Every multi-step change runs in
   one transaction.

### 2.1 Frontend data layer and the two run modes

Every page gets data through `lib/api/*`. Each function there has two
branches:

- **Live:** a REST call with `apiFetch()` (`lib/api/client.ts`) to
  `NEXT_PUBLIC_API_URL`, sending the JWT as `Authorization: Bearer ...`.
- **Mock:** the same operation against a browser database kept in
  `localStorage` (`lib/mock-db/`), seeded from `lib/mock-data/campus.ts`.

`NEXT_PUBLIC_USE_MOCKS=false` makes every feature live. Alternatively
`NEXT_PUBLIC_LIVE_FEATURES` lists the features to make live
(`auth,registration,approvals,users,menu,cafeteria,wallet,orders,courier,notifications,admin`).
The mock mode let the frontend be built and demonstrated before the
backend existed, and it is still useful for a quick demo with no server.
In live mode nothing falls back to mock data: if the API is down the page
shows the error.

`lib/hooks/useApi.ts` loads data and re-fetches when something changes. In
live mode it polls every 15 seconds, and the notification bell additionally
listens to a Server-Sent Events stream so new notifications appear at once.

### 2.2 Backend structure

```
backend/
├── app.py            create_app(): config, CORS, JSON error handlers, blueprints, worker threads
├── config.py         settings from backend/.env
├── db.py             PyMySQL connection per request, query helpers, transaction()
├── auth.py           password hashing, JWT issue/verify, @require_role, current_user()
├── security.py       rate limits (auth_rate_limits table, hashed keys)
├── uploads.py        verification document checks and storage
├── serializers.py    database rows -> the camelCase JSON the frontend types expect
├── order_flow.py     TRANSITIONS table and change_status(): the only code that changes order status
├── inventory.py      stock movements, sold-out hiding, low-stock alerts
├── kitchen_queue.py  live queue length and wait estimate
├── finance.py        money ledger, reconcile(), settlements, payouts
├── payments.py       simulated payments or the PayHere gateway
├── diet.py           dietary labels and customer preferences
├── notifier.py       notification types/categories, preferences, event emails, SSE wake-ups
├── analytics.py      dashboard numbers aggregated in SQL
├── listing.py        date filters, paging, CSV export
├── background.py     timed jobs (auto-cancel, job release, reminders, opening stock)
├── mailer.py         email outbox sender with retries
├── migrate.py        migration runner
└── routes/           15 blueprints: health, auth, admin, admin_ops, locations, menu, cafeteria,
                      orders, courier, wallet, notifications, finance, customer, stalls_admin, analytics
```

Errors are always JSON `{"error": "..."}` with a meaningful status code
(400 bad input, 401 not signed in, 403 wrong role or blocked account, 404,
409 conflict with the current state, 402 wallet too low, 423 ordering
paused, 429 rate limited, 503 payment gateway not configured).

## 3. Roles and access control

| Role | Who | Workspace |
| --- | --- | --- |
| `customer` | students, academic staff, non-academic staff (`customer_sub_role`) | browse, order, pre-order, wallet, track, rate, stalls, profile |
| `courier` | approved student riders | job board, active delivery, earnings, payouts, performance |
| `cafeteria` | staff of one vendor (`users.vendor_id`) | kitchen tickets, menu and stock, queue, earnings, analytics |
| `admin` | platform administrators | approvals, users, orders, finance, reports, settings, stalls |

- **Registration and approval.** Riders, cafeterias and customers register
  with identity documents (`verification_applications`,
  `verification_documents`). The applicant confirms their email first; only
  then does the application reach admins. Until an admin approves, sign-in
  answers 403 "under review".
- **Tokens.** A successful sign-in returns a JWT (HS256) with `sub`, `role`,
  `ver` (the user's `token_version`), `iat`, `nbf` and `exp`
  (`JWT_EXPIRES_MINUTES`, default 480). The API refuses to start in
  production without a `JWT_SECRET` of 32+ characters.
- **Every request re-reads the user.** `@require_role(...)` loads the user
  row and rejects suspended accounts and tokens whose `ver` is older than
  `token_version`. Logout, password change/reset and suspension bump
  `token_version`, so they sign the account out on every device at once.
- **Login hardening.** Password check runs against a dummy hash when the
  account doesn't exist (same timing), unknown accounts and wrong passwords
  get the same message, and rate limits apply (10 failed sign-ins per
  account per 15 minutes, 100 per IP; more in the backend README).
- **Email links** (confirm, reset) store only a SHA-256 hash of their token;
  reset links last 30 minutes, one use, newest only.
- The contract test suite checks **every protected route** answers 401
  without a token and 403 for each wrong role.

## 4. Database design

The database is built from `database/schema.sql` (20 tables), `seed.sql`
(demo data) and nine migrations (`database/migrations/001` to `009`) that
add 20 more tables, including `schema_migrations`. Prices are
`DECIMAL(10,2)`; ids are short strings (`u_cus`, `JE-1045`); all tables are
InnoDB with foreign keys.

### 4.1 Tables by area

| Area | Tables |
| --- | --- |
| Accounts | `users`, `verification_applications`, `verification_documents`, `email_verifications`, `password_resets`, `auth_rate_limits`, `email_outbox` |
| Menu and kitchen | `vendors`, `menu_items`, `inventory_movements`, `dietary_tags`, `menu_item_tags`, `campus_locations` |
| Orders | `orders`, `order_lines`, `order_status_history` |
| Delivery | `courier_jobs`, `job_declines`, `job_offers`, `rider_fee_claims`, `delivery_problems`, `delivery_fee_rates`, `pricing_changes` |
| Money | `wallets`, `wallet_transactions`, `financial_transactions`, `finance_accounts`, `payments` (card and counter payments), `refunds`, `cancellation_settlements`, `journal_entries`, `vendor_settlements`, `payout_requests`, `promo_codes`, `ledger_entries` (legacy, read-only) |
| Customer | `customer_preferences`, `saved_addresses`, `favourites`, `reviews`, `service_ratings` |
| Notifications and logs | `notifications`, `notification_reads`, `notification_preferences`, `system_logs` |
| Platform | `platform_settings` (single row), `stalls`, `schema_migrations` |

### 4.2 Core relationships

```mermaid
erDiagram
    VENDORS ||--o{ MENU_ITEMS : sells
    VENDORS ||--o{ USERS : "staff (cafeteria role)"
    USERS ||--o{ ORDERS : "places (customer)"
    USERS ||--o{ ORDERS : "delivers (courier)"
    VENDORS ||--o{ ORDERS : receives
    ORDERS ||--|{ ORDER_LINES : contains
    MENU_ITEMS ||--o{ ORDER_LINES : "ordered as"
    ORDERS ||--o{ ORDER_STATUS_HISTORY : "timeline"
    ORDERS ||--o| COURIER_JOBS : "delivery job"
    COURIER_JOBS ||--o{ JOB_OFFERS : "accept/decline/release"
    USERS ||--o| WALLETS : owns
    WALLETS ||--o{ WALLET_TRANSACTIONS : history
    ORDERS ||--o{ FINANCIAL_TRANSACTIONS : "money rows"
    MENU_ITEMS ||--o{ INVENTORY_MOVEMENTS : "stock log"
    MENU_ITEMS ||--o{ REVIEWS : rated
    ORDERS ||--o| SERVICE_RATINGS : "delivery + cleanliness"
    USERS ||--o{ NOTIFICATIONS : receives
    USERS ||--o| VERIFICATION_APPLICATIONS : applies
```

### 4.3 Migrations

`backend/migrate.py` applies numbered SQL files in order and records each in
`schema_migrations` with a checksum. It refuses duplicate numbers, badly
named files, and edits to or deletion of an applied file. A failed
migration is recorded as `failed`, stops the run and is retried next time.
A database lock stops two runs at once. Statements must be safe to repeat
(`CREATE TABLE IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`, `INSERT IGNORE`).

| # | Adds |
| --- | --- |
| 001 | `menu_items.tag`, `featured`, `users.is_online` |
| 002 | demo tags for the 9 seeded meals |
| 003 | `campus_locations` (map pins) |
| 004 | email verification, password resets, rate limits, `token_version`, email outbox |
| 005 | status history actor, pickup token, handover code, stock thresholds, `inventory_movements`, job timings |
| 006 | money ledger: `financial_transactions`, `finance_accounts`, `vendor_settlements`, `payout_requests`, `promo_codes`, `payments`, commission rates |
| 007 | dietary labels, preferences, saved addresses, service ratings, one review per meal per order, stall dates |
| 008 | notification type/category, dismissals, `notification_preferences` |
| 009 | `job_offers`, `waste` stock reason, on-time target, dashboard indexes |
| 010 | Joe assistant: conversations, messages, feedback, usage counters, settings |
| 011 | `users.faculty` |
| 012 | campus events: `campus_events`, history, notifications |
| 013 | `orders.money_model`, `commission_enabled` (off), `journal_entries` |
| 014 | cafeteria opening time |
| 015 | rider fee paid in cash: `weather_mode`, `rider_fee_hold_until`, `rider_fee_claims`, cafeteria promo codes |
| 016 | counter payments on `payments`, `cancellation_settlements`, `refunds`, ledger kinds `cancel_retention` and `rider_compensation` |
| 017 | `delivery_fee_rates` (admin-editable normal and rainy fee per category), `pricing_changes`, per-order fee parts, `delivery_problems`; rider fees up to Rs. 100 |
| 018 | Schema for the approved payment rules: per-order guarantee and deadlines, idempotent checkout, counter top-up codes and staff confirmations, top-up limits, compensation payer, settlement direction, refund settlement; no money table written |

## 5. API design

- Base URL `http://localhost:5000/api` in development. JSON in and out
  (registration and photo upload use `multipart/form-data`).
- Field names are camelCase in JSON and snake_case in the database;
  `serializers.py` converts. `tests/test_contract.py` checks that every
  `lib/api` call has a Flask route and every response carries every required
  field of the matching TypeScript type.
- Lists that can grow take `?limit=&offset=` and answer with
  `X-Total-Count` / `X-Next-Offset` headers; admin lists and reports take
  `?range=today|week|month|all` or `?from=&to=` and `?format=csv`.

Main endpoint groups (the complete table with every path is in
[`backend/README.md`](../backend/README.md#endpoints)):

| Group | Examples |
| --- | --- |
| Health | `GET /health`, `GET /health/db` |
| Auth | `POST /auth/login`, `/register`, `/logout`, `/verify-email`, `/forgot-password`, `/reset-password`, `/change-password`; `GET/PATCH /auth/me` |
| Menu (public) | `GET /menu`, `/menu/<id>`, `/vendors`, `/vendors/<id>/queue`, `/slots`, `/dietary-tags`, `/locations` |
| Customer | `POST /orders`, `GET /orders/mine`, `/orders/<id>`, `POST /orders/<id>/cancel`, `/reschedule`, `/rating`; `/me/preferences`, `/me/addresses`, `/favourites`, `/promos/check` |
| Wallet and payments | `GET /wallet`, `POST /wallet/topup`, `GET /payments/<ref>`, `POST /payments/payhere/notify`, `/stalls/<id>/support` |
| Cafeteria | `/cafeteria/orders`, `/orders/<id>/status`, `/reject`, `/cafeteria/menu`, `/inventory/<id>`, `/queue`, `/finance`, `/analytics` |
| Rider | `/courier/jobs`, `/jobs/<id>/accept|decline|pickup|complete`, `/courier/status`, `/withdraw`, `/payouts`, `/performance` |
| Notifications | `/notifications`, `/unread-count`, `/read-all`, `/preferences`, `/stream-ticket`, `/stream` |
| Admin | `/admin/approvals`, `/users`, `/orders`, `/ledger`, `/logs`, `/settings`, `/finance/*`, `/payouts`, `/vendors/*`, `/promos`, `/stalls`, `/analytics`, `/couriers/performance` |

## 6. Main workflows

### 6.1 Order lifecycle

`order_flow.TRANSITIONS` is the single list of allowed status changes and
who may make each one. `change_status()` is the only function that changes
an order's status. In one transaction it updates the order, its payment
status and rider job, restocks and refunds on a cancel, pays the rider and
credits the cafeteria on delivery, and writes `order_status_history` with
the actor.

```mermaid
stateDiagram-v2
    [*] --> placed: customer checks out
    placed --> accepted: cafeteria / admin
    placed --> cancelled: customer, cafeteria, admin, system (20 min timeout; counter payment unconfirmed 1 h before the slot)
    accepted --> preparing: cafeteria / admin
    accepted --> cancelled: customer, cafeteria, admin, system
    preparing --> ready: cafeteria / admin
    preparing --> cancelled: cafeteria / admin
    ready --> delivered: pickup collected (cafeteria / admin)
    ready --> out_for_delivery: rider picks up (courier / admin)
    ready --> cancelled: cafeteria / admin
    out_for_delivery --> delivered: rider enters handover code
    out_for_delivery --> cancelled: admin
    delivered --> [*]
    cancelled --> [*]
```

Every cancel names who caused it (`fault`: customer, cafeteria or system;
customers, cafeterias and the system default to themselves, an admin must
choose) and is settled by `settlement.py` (migration 016) in one journal
`cancel:<order>`: before the kitchen accepts, everything paid for the food is
refunded; after it accepts, when the customer is at fault, the cafeteria keeps
50% of the food (`orders.total`, never the rider fee); when the cafeteria or
J Eats is at fault, a full refund. If a rider had accepted the job, the rider
is paid the fee from the customer's wallet (customer at fault; a claim opens
if the wallet is short) or by the cafeteria (cafeteria at fault). Each cancel
writes a `cancellation_settlements` row and a `refunds` row per refund.

A rider who can't complete a picked-up delivery reports it
(`POST /api/courier/jobs/<id>/problem`, table `delivery_problems`, migration
017). The report moves no money: an admin tells the rider to retry, or cancels
the order with the usual fault rules, which closes the report.

Placing an order (`POST /api/orders`):

1. Validate lines, fulfilment, slot, delivery destination, ordering open,
   vendor open, and the **cash cutoff** for cash pickup (closes at
   `cash_cutoff_hour`, default 11:00, unless it is a pre-order). This is the
   proposal's "cash only if paid before 11 am" rule. **Cash delivery** has its
   own rule instead: one cafeteria, a slot more than an hour away, and the food
   paid at that cafeteria's counter, where staff confirm the exact amount and a
   receipt number at least 30 minutes before the slot (`payments` provider
   `cafeteria`). The rider collects only the delivery fee. The customer's wallet
   must keep that fee free as a guarantee until 24 hours after delivery. Cash
   delivery is refused while wallet top-ups are unavailable.
2. Split the cart into **one order per vendor**; prices and stock come from
   the database, never from the browser.
3. Apply a promo code (`promo_codes`: percent, fixed or free delivery, with
   limits). J Eats pays the discount, not the cafeteria.
4. Take payment: wallet (balance checked, 402 if too low), card (PayHere,
   or simulated in tests), or cash (at the counter). For delivery the rider fee
   comes from `delivery_fee_rates` (normal and rainy rate per customer
   category, edited by admins, every change in `pricing_changes`) and the
   rain switch; it is frozen on the order with its parts (`fee_category`,
   `fee_weather`, `fee_normal`, `fee_rain_surcharge`; `delivery_fee` is the
   total) and never recalculated. Checkout sends the fee it showed
   (`expectedFee`); if it changed meanwhile the order is refused (409).
5. Reserve stock (`inventory_movements` `sale`), hide sold-out items, notify
   the cafeteria and customer, assign a daily **pickup token**, and for
   delivery orders a 4-digit **handover code** only the customer sees.

All of that is one transaction: if any step fails nothing is saved.

### 6.2 Peer-to-peer delivery

```mermaid
sequenceDiagram
    participant C as Customer
    participant K as Cafeteria
    participant API as Flask API
    participant R as Rider
    C->>API: POST /orders (delivery, wallet)
    API-->>K: notification "New order"
    K->>API: accept -> preparing -> ready
    API->>API: open courier_jobs row
    API-->>R: job on the board of online riders
    R->>API: POST /courier/jobs/{id}/accept (one active job per rider)
    API-->>C: "Rider assigned"
    R->>API: POST /jobs/{id}/pickup  (order out_for_delivery)
    C-->>R: tells the 4-digit handover code
    R->>API: POST /jobs/{id}/complete {code}
    API->>API: delivered; rider paid; cafeteria credited less commission
    API-->>C: "Delivered", rate the meal and the delivery
```

- A job is visible to every online, approved rider; the first to accept
  gets it (409 for the others). A rider has one active job at a time.
- A job not collected within `jobAbandonMinutes` (default 15) goes back to
  the board; this is logged in `job_offers` as a release.
- Five wrong handover codes lock the handover and alert admins.

### 6.3 Money ledger

Every movement of money writes a `financial_transactions` row with the
balance after it, on one of four kinds of account: a user wallet, a
cafeteria (`finance_accounts` `vendor:<id>`), the platform, or a
fundraising stall. Money from outside (card, bank transfer) is marked
`external`; every internal row has an opposite row, so internal rows sum to
zero. `GET /admin/finance/reconcile` re-adds every account and reports any
balance that doesn't match its rows (for example a balance edited by hand
in phpMyAdmin).

| Event | Ledger effect |
| --- | --- |
| Online order paid | customer wallet (or card, external) -> platform |
| Counter payment confirmed (`direct-pay:<order>`) | the cafeteria holds the cash: cafeteria -> platform (the food total) |
| Order delivered (`deliver:<order>`) | platform -> cafeteria (food total), cafeteria -> platform (commission, off by default: `commission_enabled`). The rider fee is cash from customer to rider and is not booked |
| Cash pickup collected | the cafeteria kept the cash: cafeteria -> platform (the total), then the delivery rows above |
| Cancel (`cancel:<order>`) | platform -> customer wallet (wallet refund) or card (external, pending until sent); platform -> cafeteria (the 50% it keeps); customer wallet or cafeteria -> rider wallet (rider compensation) |
| Cash refund handed back (`direct-refund:<refund>`) | platform -> cafeteria (the cash it gave back) |
| Settlement | platform pays the cafeteria by bank transfer (external) |
| Rider payout | request, admin approves, wallet -> bank (external) |

### 6.4 Payments

`payments.py` supports two gateways chosen by `PAYMENT_GATEWAY`; the default
is `unavailable`, which refuses card payments and wallet top-ups (and so
cash delivery, whose wallet guarantee needs top-ups):

- `simulated` (tests only): card orders and top-ups are marked paid at once and
  still get a `payments` row. Nothing is charged.
- `payhere`: the API answers `pending` with a signed checkout form
  (`hash = MD5(merchant_id + order_id + amount + currency + MD5(secret))`),
  the browser goes to PayHere, and PayHere calls
  `/api/payments/payhere/notify`. The API checks `md5sig` and the amount,
  then marks the order paid (the kitchen is only told then). A failed
  payment cancels and restocks; a payment arriving after a cancel is
  refunded through the ledger. Without merchant settings, card payments
  answer 503 and nothing is saved.

PayHere is implemented and covered by tests against signed notifications,
but it has not been run against the PayHere sandbox from a public URL,
because nothing is deployed.

### 6.5 Inventory and live queue

- Every stock change writes `inventory_movements` (`sale`, `cancel`,
  `restock`, `adjustment`, `opening`, `waste`). An item is hidden when it
  sells out and shown again on restock, unless hidden by hand.
- Each item has a low-stock threshold (default 3) that notifies the
  cafeteria once, and optional daily opening stock.
- Queue length = walk-in line (cafeteria slider) + online orders in the
  kitchen. Wait = 1.5 min per walk-in person + remaining prep time of
  kitchen orders / 3 parallel orders. Customers see the queue on Explore
  and their own `ordersAhead` on Track Order.

### 6.6 Notifications and email

- `notify()` writes `notifications` rows (to one user, or broadcast to a
  role) with a `type` and `category`. Users switch categories on or off per
  channel (in-app, email) in `notification_preferences`.
- Live updates: the browser gets a 60-second ticket from
  `POST /notifications/stream-ticket` and opens a Server-Sent Events stream
  (`/notifications/stream?ticket=`) because browsers can't send an
  Authorization header on an EventSource.
- Emails are written to `email_outbox` inside the same transaction as the
  change, and `mailer.py` sends them in the background with retries (1, 2,
  4, 8 minutes). With no `SMTP_HOST` they are printed in the API log.

### 6.7 Background jobs

`background.py` runs every `BACKGROUND_POLL_SECONDS` (60): cancel and
refund orders still `placed` after `acceptTimeoutMinutes` (20), release
rider jobs not collected after `jobAbandonMinutes` (15), remind customer and
cafeteria `preorderReminderMinutes` (30) before a pre-order slot, and apply
daily opening stock. A MariaDB `GET_LOCK` stops two processes running the
same pass.

### 6.8 Analytics

`analytics.py` computes dashboards with SQL `GROUP BY`, `SUM` and `AVG`:
revenue, commission, daily trend, top items and categories, cancellations,
prep time (accepted to ready), delivery time (rider accept to delivered),
on-time rate against `deliveryTargetMinutes` (30), new versus returning
customers, rider acceptance rate from `job_offers`, stock sold, wasted and
sell-through per item. Definitions are documented at the top of the file.

### 6.9 Automatic rider assignment

When a delivery job opens (`order_flow._open_job`), `dispatch.offer_next` offers it to one rider instead of
broadcasting it. A rider is eligible when they are approved, Online, have a verified phone (when the setting
requires it), carry no other order, hold no other live offer, have not declined or been offered this job, and
sent a GPS fix (`POST /api/courier/presence`, every 30 s from the rider app while Online) that is fresher than
`dispatch_presence_fresh_s` (120 s), accurate and inside campus. Riders are ranked by walking/route distance to
the cafeteria's pickup point (campus router, haversine fallback) plus 500 m per active job, and must be within
`dispatch_radius_m` (3 km).

The offer lasts `dispatch_offer_seconds` (60 s). Only that rider sees the job while the offer is live; anyone else
who tries to accept gets 409. Declining, letting it expire (`dispatch.expire_offers`, run by the background worker
and lazily on the jobs list) or going Offline passes it to the next rider. After `dispatch_max_offers` (3) offers,
or when no rider is eligible, the job goes to the open board as before, so nothing waits on GPS. A unique
generated column (`courier_jobs.live_offer_courier`) makes "one live offer per rider" hold under concurrency;
accept locks the rider row, then the order and the job. Admins can switch it off, change the numbers and assign a
rider by hand from Live orders (`/api/admin/jobs/<id>/candidates`, `/assign`). Every offer, decline, expiry and
manual assignment is a `job_offers` row, and the acceptance rate counts expired offers.

Privacy: `rider_presence` holds only the latest fix, is never sent to customers or cafeterias, is deleted when the
rider goes Offline and is purged after an hour. Customers still see a rider only on their own active order through
the live tracking session, which stops at delivery.

Rider app: `RiderPresence` asks for location only after a tap (Online, or "Turn on location") unless it is
already allowed, and `RiderLocationNote` tells the rider the state: on (with accuracy), needs permission, blocked
(with how to allow it), no GPS fix, not used (outside campus, too inaccurate) or older than 2 minutes (offers
paused). In every case the rider still sees the open board.

Browser demo (mock mode): the same rules run on demo data (`lib/demo/dispatch.ts`), and positions come from a
**simulated GPS** (`lib/demo/gpsSim.ts`): each demo rider waits at a campus spot and, once assigned, walks the
shortest campus path to the canteen and then to the drop-off at walking pace, driving the map, the ETA bar and the
tracking banner. Every simulated view carries `simulated: true` and says "Simulated GPS" on screen. It only reads
demo data and `public/campus-geo.json`, never calls the API, and is only used when orders, riders and tracking are
all in demo mode; the server also refuses any position marked simulated (presence, trip fixes, customer share).

### 6.10 Complaints and complaint refunds

Customers report a problem on an accepted order (`POST /api/orders/<id>/complaints`), choose a category, describe it,
may ask for an amount and add up to 3 photos. One open complaint per order is enforced by a unique generated column.
Admins see all complaints (filters, CSV), move them to investigating, reply, add internal notes, and resolve or
reject with a reason. Cafeterias see complaints about their own orders. Every step is a `complaint_events` row and
the customer is notified.

Refund rule (approved 13 Dec 2026): a complaint refund is allowed only when the admin finds the **cafeteria at
fault** on a **delivered** order, for at most the food paid minus earlier refunds, once per order
(`refunds.complaint_id` unique, plus a cap of one complaint refund per order). It is paid to the customer's wallet
and taken from the cafeteria's J Eats balance in one balanced journal (`complaint-refund:<id>`, kind
`complaint_refund`), so `/api/admin/finance/reconcile` still balances. Cancelled orders keep the cancellation rules
in `settlement.py`; rider and platform compensation are unchanged. No refund ever goes out as cash from a rider.

### 6.11 Ratings, ETA and analytics additions

- **Meal reviews** need a delivered order containing the item and are limited to one per order and item; they are
  marked verified. Admins can remove a review with a reason (`DELETE /api/admin/reviews/<id>`), which recomputes the
  item's average.
- **ETA** (`order_eta.window`): the rider travels to the cafeteria while the kitchen cooks, so pickup is the later
  of "food ready" and "rider arrives". Rider arrival uses the live tracking session (distance left at the rider's
  vehicle speed, with a fix under 2 minutes old); with no live fix a fixed pickup allowance is added. The
  window is marked `approximate` when the cafeteria-to-drop-off route is unknown and a default trip time stood in. Answers include `readyAt`, `pickupAt` and `arriveAt`.
- **Analytics** adds the previous period of equal length with change percentages, registrations, repeat-customer
  retention, rider supply and acceptance (with expired offers), finance totals from the ledger (refunds, complaint
  refunds, what is owed to cafeterias), complaint counts and resolution time, and a "right now" operations block.
  CSV: `report=summary` and `report=riders`. Every number is a SQL query over real rows; nothing is estimated.

## 7. Frontend implementation

- **Routing:** `app/` directories map to URLs. Each role has a `layout.tsx`
  that wraps pages in `WorkspaceShell` (sidebar, header, bell, theme toggle).
- **Components:** `components/ui` (buttons, cards, badges, steppers, star
  rating, slot picker), `components/food`, `components/orders`
  (`TrackOrderView`, `CampusRoute`, `JobCard`), `components/admin`,
  `components/customer`, `components/layout`.
- **State:** `lib/stores/auth.ts` (session, persisted), `cart.ts`,
  `notifications.ts`.
- **Types:** `lib/types.ts` defines `User`, `MenuItem`, `Order`,
  `CourierJob`, `Wallet` and others; the backend contract tests read this
  file to check response shapes.
- **Campus map:** `app/customer/map` and `components/orders/CampusRoute.tsx`
  draw a schematic SVG of campus pins from `campus_locations`. It is not a
  real map and has no GPS.
- **Theme:** light and dark logos and colour tokens in `app/globals.css`.

## 8. Configuration

Backend (`backend/.env`, template in `backend/.env.example`): `DB_HOST`,
`DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, `JWT_SECRET`,
`JWT_EXPIRES_MINUTES`, `FRONTEND_ORIGINS`, `FRONTEND_URL`, `SMTP_*`,
`MAIL_FROM`, `EMAIL_WORKER`, `BACKGROUND_JOBS`, `BACKGROUND_POLL_SECONDS`,
`NOTIFY_STREAM_SECONDS`, `MAX_DOCUMENT_MB`, `PAYMENT_GATEWAY`,
`PAYHERE_MERCHANT_ID`, `PAYHERE_MERCHANT_SECRET`, `PAYHERE_SANDBOX`,
`API_PUBLIC_URL`, `RATE_LIMITS_ENABLED`, and Joe's `GEMINI_API_KEY`,
`GEMINI_MODEL` and `AI_*` settings (listed in
[joe-assistant.md](joe-assistant.md#settings-backendenv)).

Frontend (`.env.local`, template in `.env.example`): `NEXT_PUBLIC_API_URL`,
`NEXT_PUBLIC_USE_MOCKS`, `NEXT_PUBLIC_LIVE_FEATURES`,
`NEXT_PUBLIC_SHOW_DEMO_LOGINS`.

Platform settings changed by admins at runtime (`platform_settings`):
delivery fee, rider payout per delivery, cash cutoff hour, ordering on/off,
background job timings, on-time delivery target.

## 9. Security summary

| Concern | Measure |
| --- | --- |
| SQL injection | parameterised queries only (`%s`), no string-built SQL with user input |
| Passwords | Werkzeug PBKDF2 hashes; never returned by the API |
| Sessions | signed JWT, `token_version` revocation, suspended users cut off on the next request |
| Brute force | per-account and per-IP rate limits with `Retry-After` |
| Account enumeration | identical messages and timing for unknown accounts; reset and resend always answer `ok` |
| Uploads | type and size checks, files outside the web root, admin-only download, path traversal refused |
| Payments | PayHere signatures verified, amount checked, merchant secret never sent to the browser |
| CSV export | cells starting like a formula are written as text |
| CORS | only `FRONTEND_ORIGINS` |
| Secrets | `.env` files are gitignored; CI uses a throwaway database password; the Gemini key is read only by the Flask server and never sent to the browser or logged |
| AI assistant (Joe) | read-only tools that run as the signed-in user; ids from Gemini re-read from MariaDB with owner checks; values in replies filled from the database; personal details redacted; no message text in logs; atomic per-user and platform limits; admin kill switch ([details](joe-assistant.md)) |

Before any public deployment: change every seeded password (`demo123`),
set a strong `JWT_SECRET`, run with `FLASK_DEBUG=false` behind a threaded
production server and HTTPS, and keep `NEXT_PUBLIC_SHOW_DEMO_LOGINS=false`.

## 10. Development environment

See the [README](../README.md#getting-started) for setup steps. In short:
XAMPP (MariaDB + phpMyAdmin) or any MariaDB 10.5+, Python 3.11+ in a
virtual environment, Node.js 20+ for Next.js, VS Code, and GitHub for
version control and CI.

## 11. Not built yet and known limitations

| Proposal item | Status |
| --- | --- |
| Gemini AI assistant chatbot | Built as Joe (read-only): answers about food, the user's own orders, wallet and payments, and how J-Eats works, in English and Tamil (Sinhala in beta). It cannot place or cancel orders or move money. See [joe-assistant.md](joe-assistant.md). |
| Interactive map with live tracking | Built: street basemap, live rider position during an active delivery (own order only), stops at delivery. |
| Courier matching "based on location and availability" | Built (§6.9): the nearest eligible rider with a fresh GPS fix gets a timed offer; the open board is the fallback. The browser demo runs the same rules with simulated GPS. |
| Mobile application | Not built. The web app is responsive and works in phone browsers; it is not an installable PWA or native app. |
| Live deployment (Vercel + Render/AWS) | Not done. The system runs locally; nothing is deployed. |
| Real card payments | **Pending deployment.** PayHere code exists but is not ready: it needs a public HTTPS deployment, a merchant account and sandbox testing before it can be switched on. Until then online payment is not operational; the default is `unavailable`. Food is paid by wallet or in cash at the cafeteria counter only; riders never collect the food payment. |
| Real emails | Need an SMTP server (`SMTP_*`); otherwise emails are printed in the API log. |
| Production server | `python app.py` is Flask's development server. Production runs gunicorn with threads plus separate `background.py` and `mailer.py` processes (`backend/Procfile`, `docs/deployment.md`). |
| Frontend automated tests | Unit tests for the money helpers (`npm test`, `tests/frontend/`); screens are checked by TypeScript, ESLint and a production build. |
| `my-react-app/` | An unused Vite starter left in the repository; it is not part of the app. |
