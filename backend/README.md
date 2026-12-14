# J Eats API (Flask)

This folder is the Python backend. It connects to MariaDB and serves every
feature the frontend uses in live mode: sign-in and registration, admin
approvals and dashboards, menu, vendors, reviews, cafeteria kitchen and stock,
orders, rider jobs, wallet, notifications and campus map locations. The full
list is under [Endpoints](#endpoints).

```
backend/
├── app.py            # starts Flask, turns on CORS, registers routes
├── config.py         # reads settings from .env
├── db.py             # MySQL connection, query helpers, transaction()
├── auth.py           # password hashing, JWT tokens, @require_role
├── uploads.py        # verification document checks and storage
├── serializers.py    # database rows -> the JSON shapes the frontend uses
├── migrate.py        # applies database/migrations/ (python migrate.py)
├── order_flow.py     # the one place an order's status changes (allowed transitions)
├── inventory.py      # stock changes, sold out / low-stock alerts, movement log
├── kitchen_queue.py  # live queue length and wait estimate
├── background.py     # auto-cancel, reopen rider jobs, pre-order reminders, opening stock
├── finance.py        # the money ledger: every movement writes financial_transactions; reconcile()
├── payments.py       # card payments: off by default, simulated in tests, or the PayHere gateway
├── finance_inspect.py # read-only money report (python finance_inspect.py [--json])
├── diet.py           # dietary labels on menu items and customer preferences
├── notifier.py       # notification types and categories, preferences, event emails, live-update signal
├── analytics.py      # dashboard numbers added up in SQL (definitions at the top of the file)
├── listing.py        # date filters, paging and CSV export for admin lists
├── routes/
│   ├── __init__.py   # registers every route group under /api
│   ├── health.py     # GET /api/health and GET /api/health/db
│   ├── auth.py       # /api/auth/login, /register, /me, /logout
│   ├── admin.py      # /api/admin/approvals, /api/admin/documents/<id>
│   ├── locations.py  # /api/locations (campus map pins)
│   ├── finance.py    # /api/admin/finance/*, payouts, settlements, promo codes, /api/cafeteria/finance
│   ├── customer.py   # /api/me/preferences, /api/me/addresses, POST /api/orders/<id>/rating
│   ├── stalls_admin.py # /api/admin/stalls (fundraising stalls)
│   ├── analytics.py  # /api/admin/analytics, /api/cafeteria/analytics, courier performance
│   └── ...           # menu, cafeteria, orders, courier, wallet, notifications, admin_ops
├── tests/            # pytest, runs against a throwaway database
├── uploads/          # uploaded documents (created automatically, gitignored)
├── requirements.txt  # Python packages
└── .env.example      # copy to .env and fill in
```

## 1. Start MySQL in XAMPP and load the database

1. Open the **XAMPP Control Panel** and click **Start** next to **MySQL**
   (Apache too, if you want phpMyAdmin).
2. Open http://localhost/phpmyadmin
3. Click the **Import** tab, choose `database/schema.sql`, click **Import**.
   This creates the `j_eats` database with 20 tables.
4. Click the new **j_eats** database on the left, then **Import** again and choose
   `database/seed.sql`. This adds the demo data.
5. After step 3 below (your `.env`), run `python migrate.py` in this folder to
   apply the database migrations. See [Database migrations](#database-migrations).

## 2. Install Python packages (first time only)

You need Python 3.11 or newer (Joe's `google-genai` SDK needs it). In a terminal, from the project folder:

```bash
cd backend
python -m venv .venv
```

Turn on the virtual environment:

- Windows (PowerShell): `.venv\Scripts\Activate.ps1`
- Windows (cmd): `.venv\Scripts\activate.bat`
- Mac / Linux: `source .venv/bin/activate`

Then install:

```bash
pip install -r requirements.txt
```

## 3. Create your .env

Copy `.env.example` to a new file called `.env` in this folder.

- Windows: `copy .env.example .env`
- Mac / Linux: `cp .env.example .env`

XAMPP's MySQL uses user `root` with **no password** by default, so the example
values usually work as they are. If you set a MySQL password, put it in
`DB_PASSWORD`. If MariaDB runs on another port (for example 3307), set `DB_PORT`.
`.env` is ignored by git, so it never gets pushed.

Set `JWT_SECRET` to a long random string. Generate one with:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

### Email (optional for development)

With `SMTP_HOST` empty, every email the API would send (confirmation links,
password resets) is printed in the terminal running `python app.py`, so you
can copy the link from there. To really send email, fill in the `SMTP_*`
lines in `.env`. For Gmail, turn on 2-Step Verification and create an
App Password at https://myaccount.google.com/apppasswords, then:

```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_SECURITY=starttls
SMTP_USER=you@gmail.com
SMTP_PASSWORD=the 16-character app password
FRONTEND_URL=http://localhost:3000
```

Requests never wait for the mail server. They add a row to `email_outbox`,
and a background sender started by `python app.py` delivers it within a few
seconds. A failed send is retried after 1, 2, 4 and 8 minutes, then marked
`failed` (see `last_error`). To send from a separate process instead, set
`EMAIL_WORKER=false` and run `python mailer.py` (or `python mailer.py --once`
from a scheduled job). Emails holding a one-time link have their body wiped
once sent.

```sql
SELECT id, to_email, kind, status, attempts, last_error, sent_at FROM email_outbox ORDER BY id DESC LIMIT 20;
```

## 4. Run the API

```bash
python app.py
```

Then open these in your browser:

| URL | What you should see |
| --- | --- |
| http://localhost:5000/api/health | `{"status": "ok", ...}` - Flask is running |
| http://localhost:5000/api/health/db | `"status": "ok"`, `"table_count": 40` (20 from schema.sql + 20 added by migrations, including `schema_migrations`), and row counts like `"users": 15` - MySQL is connected |

If `/api/health/db` shows `"status": "error"`, read the `message`:

- **Can't connect to MySQL server** - MySQL isn't started in XAMPP, or `DB_PORT` is wrong.
- **Access denied for user 'root'** - `DB_PASSWORD` in `.env` doesn't match.
- **Unknown database 'j_eats'** - you haven't imported `database/schema.sql` yet.

## Connecting the Next.js frontend

The frontend calls `NEXT_PUBLIC_API_URL`, which is already
`http://localhost:5000/api` in the root `.env.example`. CORS here allows
`http://localhost:3000` (set in `FRONTEND_ORIGINS`).

To run the whole app on MariaDB, create `.env.local` in the project root with:

```
NEXT_PUBLIC_API_URL=http://localhost:5000/api
NEXT_PUBLIC_USE_MOCKS=false
```

To switch only some features, keep `NEXT_PUBLIC_USE_MOCKS=true` and list them,
for example `NEXT_PUBLIC_LIVE_FEATURES=auth,registration,approvals,users,menu,cafeteria,wallet,orders,courier,notifications,admin`. Pages that aren't listed keep
the browser mock data, so a mix can show different numbers on different pages.

If your `j_eats` database was created before these changes, back it up and run
`python migrate.py` (see below), then restart Flask.

With `NEXT_PUBLIC_USE_MOCKS=false` nothing falls back to the browser demo data:
if Flask or MariaDB is down, pages show the error (for example "Cannot reach the
J Eats API. Is the Flask server running?") instead of sample food.

Restart `npm run dev` after changing it. Sign in with the seeded accounts and
their real password, `demo123`.

Against the API the login pages hide the demo shortcuts (quick sign-in buttons,
demo account hints, the pre-filled password), so a published site never shows
them. To keep them while you test locally, also add
`NEXT_PUBLIC_SHOW_DEMO_LOGINS=true` to `.env.local`. Before publishing, change
the seeded passwords (every seeded account uses `demo123`, including the admin).

## Endpoints

| Method | Path | Who | What |
| --- | --- | --- | --- |
| POST | `/api/auth/login` | anyone | `{role, identifier, password, customerSubRole?}` -> `{user, token}` |
| POST | `/api/auth/register` | anyone | multipart form from the registration pages -> `{status: "pending"}` |
| GET / PATCH | `/api/auth/me` | signed in | read / update name and phone |
| POST | `/api/auth/logout` | anyone | with a valid token, signs the account out on every device |
| POST | `/api/auth/verify-email` | anyone | `{token}` from the emailed link -> `{ok, email, alreadyVerified}` |
| POST | `/api/auth/resend-verification` | anyone | `{email}` -> `{ok}`; same answer whether or not the account exists |
| POST | `/api/auth/reset-password` | anyone | `{token, password}` from the emailed link; signs out everywhere |
| POST | `/api/auth/change-password` | signed in | `{currentPassword, newPassword}` -> `{ok, user, token}`; other devices are signed out |
| GET | `/api/admin/approvals` | admin | every application, pending first; `emailVerified` says whether the applicant confirmed their email, `faculty` is set for students |
| POST | `/api/admin/approvals/<id>` | admin | `{status: "approved" \| "rejected"}`; pending applications only; approving needs a confirmed email (409 otherwise) |
| POST | `/api/admin/approvals/bulk` | admin | `{ids: [...]}` (at most 200): approves the pending, email-confirmed ones; returns `{approved, skipped: [{id, name, reason}]}` and writes one audit log line |
| POST | `/api/admin/approvals/<id>/resend-verification` | admin | a new confirmation email to an applicant who hasn't confirmed yet (at most one every 2 minutes) |
| GET | `/api/admin/documents/<id>` | admin | an uploaded verification document |
| GET | `/api/menu`, `/api/menu/<id or slug>`, `/api/menu/<id>/related` | anyone | menu items, each with `dietTags`; `/api/menu?diet=vegetarian,nut_free` keeps items meeting every label |
| GET | `/api/dietary-tags` | anyone | the dietary labels (vegetarian, vegan, halal, no beef, no pork, nut free, dairy free, gluten free, egg free) |
| GET / PUT | `/api/me/preferences` | customer | `{dietTags, options}`; PUT `{dietTags}` replaces the list |
| POST | `/api/me/preferences/check` | customer | `{itemIds}` -> `{warnings: [{itemId, name, missing}]}` meals that miss a preference |
| GET / POST / PATCH / DELETE | `/api/me/addresses`, `/api/me/addresses/<id>` | customer | saved delivery addresses `{label, locationId?, destination?, note?, isDefault?}`, up to 10, always one default |
| POST | `/api/orders/<id>/rating` | customer | `{deliveryRating?, cleanlinessRating?, comment?}` once per delivered order; shows on the order as `serviceRating` |
| GET / POST / PATCH / DELETE | `/api/admin/stalls`, `/admin/stalls/<id>`, GET `/admin/stalls/<id>/donations` | admin | fundraising stalls with donation counts; open, edit, close (`active`, `endsOn`); delete only if it never received money |
| GET / POST | `/api/menu/<id>/reviews`, GET `/api/reviews` | anyone / customer | reviews (posting updates the item's rating); posting needs a delivered order with that item (403 otherwise) and allows one review per order and item (409) |
| GET | `/api/vendors`, `/api/vendors/<id>` | anyone | cafeterias with their live queue (`queue`), `waitMinutes` and `cleanlinessRating` / `cleanlinessCount` |
| GET | `/api/vendors/<id>/queue?orderId=` | anyone | `{walkIn, activeOrders, queueLength, waitMinutes}`; with your own `orderId`, also `ordersAhead` and `orderWaitMinutes` |
| GET | `/api/slots?date=yyyy-mm-dd` | anyone | pickup / delivery slots (6 orders per slot) |
| GET / POST | `/api/favourites`, `/api/favourites/<item_id>` | signed in | list / toggle favourites |
| GET | `/api/admin/users` | admin | every account (never password hashes) |
| POST | `/api/admin/users/<id>/status` | admin | `{status: "active" \| "suspended"}`; admins can't be suspended |
| POST | `/api/auth/forgot-password` | anyone | `{email}` -> `{ok}`; emails a reset link (30 min, one use); same answer whether or not the account exists |
| GET / PATCH / POST / DELETE | `/api/cafeteria/vendor`, `/menu`, `/inventory/<id>`, `/queue` | cafeteria | my kitchen, menu items, stock (plus `lowStockThreshold`, `dailyOpeningStock`), photos and walk-in queue |
| GET | `/api/cafeteria/inventory/history?itemId=&limit=` | cafeteria | stock movements, newest first |
| GET | `/api/media/menu/<file>` | anyone | uploaded food photos |
| GET | `/api/wallet`, POST `/api/wallet/topup` | signed in | wallet and top-ups (Rs. 100 to 50,000); with PayHere the answer is `pending` plus a `checkout` form |
| GET | `/api/payments/<ref>` | signed in | one of my card payments or top-ups and its status |
| POST | `/api/payments/payhere/notify` | PayHere | payment notification (form post, checked by its `md5sig`) |
| GET / POST | `/api/stalls`, `/api/stalls/<id>/support` | anyone / customer | open fundraising stalls, paid from the wallet |
| POST | `/api/promos/check` | customer | preview a promo code (codes live in `promo_codes`) |
| POST | `/api/orders` | customer | place an order (one per vendor); prices and stock come from the database; `addressId` uses a saved address; the answer lists `dietWarnings` |
| GET | `/api/orders/mine`, `/api/orders/latest`, `/api/orders/<id>` | customer (or its kitchen, rider, admin) | orders and tracking |
| POST | `/api/orders/<id>/cancel`, `/reschedule`; GET `/receipt` | customer | cancel (refund + restock), new slot, receipt text |
| GET | `/api/orders/<id>/receipt-data` | the order's customer, admin | the structured receipt behind the receipt page, PDF and print (receipts.py); 409 `{code}` while there is no receipt yet (`payment_pending`, `payment_failed`, `not_charged`) |
| GET / POST | `/api/cafeteria/orders`, `/orders/<id>/status`, `/orders/<id>/reject`, GET `/cafeteria/stats` | cafeteria | kitchen tickets; "ready" on a delivery order opens a rider job |
| GET / POST | `/api/courier/jobs`, `/jobs/active`, `/jobs/<id>/accept \| decline \| pickup \| complete` | rider | delivery jobs; `complete` needs `{code}` (the customer's handover code) and pays the rider's wallet |
| GET / POST | `/api/courier/status`, `/courier/stats`, `/courier/withdraw`, GET `/courier/payouts` | rider | Online switch, earnings (with `pendingPayout`), payout request `{amount?}` for an admin to approve, my requests |
| GET / POST | `/api/notifications?limit=&before=&unread=&category=`, `/notifications/<id>/read`, `/notifications/read-all` | signed in | my notifications and role broadcasts, newest first (40 by default, up to 100); header `X-Next-Before` holds the `before` for the next page |
| GET | `/api/notifications/unread-count` | signed in | `{unread}` |
| DELETE | `/api/notifications/<id>`, `/api/notifications?read=true` | signed in | remove one, or every read one (without `?read=true`: all), from my list |
| GET / PUT | `/api/notifications/preferences` | signed in | my in-app and email switches per category; PUT `{preferences: [{category, inApp?, email?}]}` |
| POST / GET | `/api/notifications/stream-ticket`, `/api/notifications/stream?ticket=` | signed in / ticket | live updates by Server-Sent Events (see Phase 5) |
| GET | `/api/admin/ledger`, `/admin/logs`, `/admin/stats`, `/admin/analytics/peak`, `/admin/orders` | admin | dashboards; the lists take date filters, `?limit=&offset=` and `?format=csv` (see Phase 6) |
| GET | `/api/admin/analytics?range=\|from=&to=` | admin | totals, commission, daily trend, top items and categories, cancellations, prep and delivery times, ratings by cafeteria, new vs returning customers, plus `compare` (the same totals for the previous period of equal length and the change), `registrations`, `retention`, `riders`, `finance`, `complaints` and `operations` (right now); `?format=csv` downloads the daily trend, `&report=summary` the totals against the previous period, `&report=riders` the rider table |
| GET | `/api/cafeteria/analytics?range=` | cafeteria | my totals, prep times, stock sold / wasted / sell-through per item, ratings with star counts, busiest hours and days |
| GET | `/api/courier/performance?range=` | rider | my deliveries, earnings, accept-to-deliver and trip times, on-time and acceptance rates, delivery rating |
| GET | `/api/admin/couriers/performance?range=&sort=` | admin | every approved rider ranked (`deliveries`, `onTime`, `speed`, `rating`, `acceptance`, `earnings`); `?format=csv` |
| POST | `/api/admin/orders/<id>/status`, `/api/admin/orders/<id>/cancel` | admin | `{status, note?}` one allowed step; `{reason}` cancel and refund any active order |
| GET | `/api/admin/finance/summary?range=today\|week\|month\|all` | admin | sales (online, cash), refunds, top-ups, donations, commission, rider earnings, settlements, platform revenue, balances, pending payouts, reconciliation status |
| GET | `/api/admin/finance/reconcile` | admin | every wallet, cafeteria, platform and stall balance checked against the ledger -> `{ok, checked, problems}` |
| GET | `/api/admin/finance/transactions?accountType=&accountId=&kind=&orderId=&before=&limit=` | admin | ledger rows, newest first; `nextBefore` pages |
| GET / POST | `/api/admin/payouts?status=`, `/admin/payouts/<id>/approve \| reject` | admin | rider payout requests; approve `{reference?}` takes the money from the wallet, reject needs `{reason}` |
| GET / PATCH / POST | `/api/admin/vendors/finance`, `/admin/vendors/<id>/commission`, `/admin/vendors/<id>/settlements`, GET `/admin/settlements` | admin | what each cafeteria is owed; `{rate}` commission percent (0 to 50, new orders only; 409 while commission is turned off); pay a cafeteria `{amount?, reference?, method?}` |
| GET / POST / PATCH | `/api/admin/promos`, `/admin/promos/<code>` | admin | promo codes: `percent`, `fixed` or `free_delivery`, with minimum subtotal, first order only, per-customer and total limits, start and end dates, on/off |
| GET | `/api/cafeteria/finance` | cafeteria | my balance, earnings, commission, cash kept, settlements and ledger rows |
| GET / PUT | `/api/admin/settings` | signed in / admin | platform settings (fees, cash cutoff, ordering on/off, background job timings, on-time delivery target, `weatherMode`, and `riderFees`: normal and rainy delivery fee per customer category, whole rupees, normal ≤ rainy ≤ 100); GET also returns the read-only `paymentGateway` (`unavailable`, `simulated` or `payhere`) and, for a customer, `myRiderFee` with its parts. Every rate change and weather switch is recorded with the admin |
| GET | `/api/admin/pricing-changes?limit=` | admin | that change history (who, when, old and new value), newest first |
| GET | `/api/admin/rider-fee-claims?status=` and POST `/<id>/approve`, `/<id>/reject` | admin | riders' reports that a customer didn't pay the cash fee |
| GET | `/api/admin/delivery-problems?status=` and POST `/<id>/retry {note}` | admin | riders' delivery-problem reports; retry tells the rider to try again (no money moves). To give up, `POST /api/admin/orders/<id>/cancel {reason, fault}` closes the report and settles by fault |
| GET | `/api/admin/refunds` and POST `/<id>/sent`, `/<id>/failed` | admin | refund records; card refunds stay pending until marked sent (or failed) |
| GET | `/api/cafeteria/direct-payments` | cafeteria | cash delivery orders waiting for the food payment at my counter |
| POST | `/api/cafeteria/orders/<id>/direct-payment {receipt, amount}`, `/direct-payment/reject {reason}` | cafeteria | confirm the counter payment (the amount must equal the food total exactly; receipt unique per cafeteria; at least 30 minutes before the slot) or reject it (the order is cancelled) |
| POST | `/api/cafeteria/refunds/<id>/returned {note?}` | cafeteria | record handing a counter-paid refund back in cash |
| POST | `/api/courier/jobs/<id>/fee-claim {note?}`, `/problem {reason, note?}` | courier | report an unpaid cash fee (within 24 h of delivery), or a delivery that can't be completed (`no_answer`, `address`, `refused`, `other`) |
| POST | `/api/admin/reset` | admin | always refused: the demo reset never touches MariaDB |
| GET | `/api/locations`, `/api/locations?kind=pickup` | anyone | campus map pins (cafeterias, pickup points) from `campus_locations` |
| POST / DELETE | `/api/courier/presence {lat, lng, accuracy}` | rider | while Online, the app sends the rider's GPS fix every 30 s for automatic assignment; answers `{used, reason?}` (`low_accuracy`, `outside_campus`, `offline` are not stored). DELETE forgets it; going Offline does too. Never shown to customers |
| GET | `/api/admin/dispatch` | admin | auto-assignment settings, online riders with a fresh location, open offers and jobs waiting on the board |
| GET / POST | `/api/admin/jobs/<id>/candidates`, `/api/admin/jobs/<id>/assign {courierId}` | admin | riders ranked by distance and workload, with the reason a rider can't take it; manual assignment (the rider, customer and cafeteria are told) |
| PUT | `/api/admin/dispatch/settings` | admin | `{autoDispatch?, offerSeconds? (15–600), maxOffers? (1–20), presenceFreshSeconds? (30–1800), radiusM? (100–20000)}` |
| POST | `/api/orders/<id>/complaints {category, description, requestedAmount?}` | customer | report a problem with my own order once the cafeteria has accepted it (categories: `missing_item`, `wrong_item`, `food_quality`, `late_delivery`, `rider_conduct`, `refund_issue`, `payment_issue`, `other`); one open complaint per order |
| GET | `/api/complaints/mine`, `/api/complaints/<id>` | customer / admin | my complaints; one complaint with its history, evidence and (for admins) internal notes and the refundable amount |
| POST | `/api/complaints/<id>/messages {body, internal?}`, `/evidence` (multipart, up to 3 photos); GET `/evidence/<n>` | customer / admin | replies; admins may add internal notes the customer never sees |
| GET | `/api/admin/complaints?status=&category=&from=&to=&format=csv` | admin | every complaint with filters and CSV export |
| POST | `/api/admin/complaints/<id>/investigate {note?}`, `/resolve {response, fault, refundAmount?}`, `/reject {response}` (the reason) | admin | a refund is allowed only with `fault = cafeteria`, on a delivered order, up to the food paid minus earlier refunds, once per order; it goes to the customer's wallet and comes off the cafeteria's balance in one balanced journal |
| GET | `/api/cafeteria/complaints`, `/api/me/refunds` | cafeteria / customer | complaints about my cafeteria; my refund history (cancellation and complaint refunds) |
| DELETE | `/api/admin/reviews/<id> {reason}` | admin | remove a meal review (the item's average is recomputed) |

Send the token as `Authorization: Bearer <token>`. Tokens expire after
`JWT_EXPIRES_MINUTES`. Every request re-reads the user from the database, so
suspending or rejecting an account takes effect immediately.

### Accounts and security (Phase 1)

- **Email confirmation.** Registering emails a link to `/verify-email?token=...`
  (valid 24 h). Until it is clicked the applicant can't sign in, and admins
  don't see the application or get the "New ... application" notice.
  Accounts that existed before migration 004 count as confirmed.
- **Password reset.** `/forgot-password` emails a link to
  `/reset-password?token=...` (valid 30 min, one use, only the newest link
  works). Resetting also confirms the email address.
- **Signing out everywhere.** `users.token_version` is inside every token.
  Logout, a password change or reset, and suspension bump it, so older tokens
  get 401. Tokens issued before Phase 1 carry no version and keep working
  until they expire.
- **Rate limits** (HTTP 429 with `Retry-After`), stored in `auth_rate_limits`
  with hashed keys (shared across workers): 10 failed sign-ins per account per
  15 min, 100 per IP; 20 new accounts per IP per hour; 3 reset or confirmation
  emails per address per hour, 20 per IP; 30 wrong email links per IP per 15 min;
  10 wrong current passwords per account per 15 min; MFA verify/send buckets;
  plus Campus Shield Phase E per-account soft limits for order create/cancel,
  job accept, wallet top-up, complaints, stream tickets, uploads and reauth
  (see `Config.RATE_LIMITS`). Change them there, or set `RATE_LIMITS_ENABLED=false`.
  Per-IP limits are loose on purpose, because campus Wi-Fi puts many students
  behind one address. Limits never permanently lock an account.
- **Admin Security Centre** (Phase F): `/admin/security*` APIs and the admin UI
  under `/admin/security` read `security_audit_events` and `security_alerts`
  (migrations 036–037). Session revoke and MFA reset reuse existing secure flows.
- Links store only a SHA-256 hash of their token in the database.

Approving an application updates `verification_applications` and the matching
`users` row in one transaction. It also creates an empty `wallets` row for
customers and riders, and a `vendors` row for a cafeteria that doesn't have one,
the same as the demo did.

### Orders, inventory and queue (Phase 2)

- **One order flow.** `order_flow.py` holds `TRANSITIONS`, the list of every
  allowed status change and which roles may make it. `change_status()` is the
  only code that changes an order's status: it updates the order, its payment
  status and its rider job together, restocks and refunds on a cancel, pays the
  rider on delivery, and writes `order_status_history` with `actor_id` and
  `actor_role` (`system` for background jobs). The timeline in the API shows it as `by`.
- **Admin override.** An admin can move an order one allowed step, or cancel any
  active order with a reason (paid orders are refunded, stock goes back).
- **Handover code.** Delivery orders get a 4-digit code that only the customer
  (and admins) can see, on Track Order. The rider types it in to finish the
  delivery. Five wrong codes lock the handover and notify admins, who can
  finish it with the override.
- **Pickup token.** Each order gets a number, 1, 2, 3 ... per cafeteria per
  day, shown on Track Order and on the kitchen ticket.
- **Inventory.** Every stock change writes an `inventory_movements` row (sale,
  cancel, restock, adjustment, opening). An item is hidden when it sells out
  and shown again when restocked, unless the cafeteria hid it by hand. Each
  item has a `low_stock_threshold` (default 3); crossing it notifies the
  cafeteria once. An optional `daily_opening_stock` resets the stock each day,
  starting the day after it is set.
- **Live queue.** Queue length is the walk-in line the cafeteria sets with its
  slider plus online orders in the kitchen (accepted, preparing, and pickup
  orders ready at the counter). Wait time is 1.5 minutes per walk-in person
  plus the kitchen's remaining prep time divided by 3 (orders cooked at once).
  Each order's prep time is its slowest item. See `kitchen_queue.py`.
- **Background jobs** (`background.py`), every minute: cancel and refund orders
  still `placed` after 20 minutes (pre-orders: at their slot time), give a job
  back to other riders when the rider who accepted it hasn't collected it within
  15 minutes, remind the customer and cafeteria 30 minutes before a pre-order's
  slot, and apply daily opening stock. Admins change the three timings in the
  settings (`acceptTimeoutMinutes`, `jobAbandonMinutes`, `preorderReminderMinutes`).
  `python app.py` runs them in a background thread. To run them in their own
  process instead, set `BACKGROUND_JOBS=false` and run `python background.py`
  (or `python background.py --once` from a scheduled task). A database lock
  stops two processes running the same pass.

**After migrating an existing database:** the first background pass cancels
and refunds every order that is still `placed` and older than the timeout,
including old demo orders such as the seeded pre-order `JE-1043`. A cash
delivery order waiting for its counter payment is not on that timeout: it is
cancelled when the payment is still unconfirmed 30 minutes before its slot (config.DIRECT_PAY_LEAD_MINUTES).

### Money (Phase 3)

- **One ledger.** Every movement of money writes a `financial_transactions`
  row on one account, with that account's balance after it: a user wallet
  (`wallets`), a cafeteria (`finance_accounts` `vendor:<id>`, what J Eats owes
  it), the platform (`finance_accounts` `platform`, J Eats' own money) or a
  fundraising stall (`stalls.raised`). Rows link the user, vendor, order and
  stall involved. Money entering or leaving J Eats (card, bank transfer) is
  marked `external`; every other row has an opposite row on another account.
  `finance.py` explains each flow.
- **An order's money.** Paying online moves the total to the platform (wallet
  orders from the wallet, card orders from the card). On delivery the
  cafeteria is credited the food subtotal and charged the commission rate
  fixed on the order when it was placed. J Eats charges no commission: while
  `platform_settings.commission_enabled` is FALSE (the default, migration 013)
  new orders are fixed at 0%, and `vendors.commission_rate` is kept on file
  untouched for if commission is ever turned on. The rider is paid from the
  platform. A cash order reaches the
  ledger on delivery: the cafeteria kept the cash, so its balance goes down by
  the total. Promo discounts are paid by J Eats, never by the cafeteria.
  Cancelling follows `settlement.py` (migration 016): before the kitchen
  accepts, a full refund; after it accepts, when the customer cancels, the
  cafeteria keeps 50% of the food (never the rider fee); when the cafeteria or
  J Eats is at fault, a full refund. A rider who already accepted is paid the
  fee from the customer's wallet (customer at fault) or by the cafeteria.
  Card refunds and cash refunds of counter-paid orders stay pending in
  `refunds` until staff record them.
- **Cafeteria settlements.** An admin pays a cafeteria what it is owed
  (`vendor_settlements`). A negative balance means it owes J Eats for cash
  orders; later online sales pay that off.
- **Rider payouts.** `POST /courier/withdraw` now creates a request. The money
  stays in the rider's wallet until an admin approves it, then leaves by bank
  transfer. One request at a time per rider.
- **Promo codes** are rows in `promo_codes`. FIRSTBITE and CAMPUSCREW were
  moved there with the same rules. A checkout split over several cafeterias
  counts as one use.
- **Reconciliation.** `/admin/finance/reconcile` checks every balance against
  the sum of its rows and its last running balance, and that internal rows add
  up to zero. A balance edited by hand in phpMyAdmin shows up here.
- **Old data.** Migration 006 gives every wallet and stall an `opening` row
  for its balance, and copies `ledger_entries` in as `legacy` rows so the
  Ledger page keeps its history. `ledger_entries` is no longer written.

### Customer features (Phase 4)

- **Dietary labels.** `dietary_tags` holds the labels; `menu_item_tags` says
  which labels a meal meets. Cafeterias set them with `dietTags` on
  `POST /cafeteria/menu` and `PATCH /cafeteria/inventory/<id>`. Migration 007
  labels the 9 demo items from their descriptions; check them for your real
  menu.
- **Preferences.** A customer picks the labels they need on the Profile page
  (`customer_preferences`). Checkout lists meals in the cart that miss one, and
  the order answer carries the same `dietWarnings`. It warns, it never blocks.
- **Saved addresses** (`saved_addresses`) are a campus map pin and/or a typed
  place, with a note for the rider. Checkout offers them for delivery; with
  `addressId` the server fills the destination as `place · note`.
- **Service ratings.** One `service_ratings` row per delivered order:
  cleanliness for the cafeteria and, for orders a rider brought, delivery. The
  Profile page shows the two star rows under "Rate a meal" for a delivered
  order. Averages show on `/vendors`, `/cafeteria/stats` and
  `/courier/stats` (`deliveryRating`).
- **One review per meal per order.** `reviews` has a unique key on
  `(order_id, item_id)`; a second review of the same meal from the same order
  gets 409. A review that names an order without that meal is kept but not
  linked to the order. Migration 007 unlinks older duplicates (the earliest
  keeps the link) before adding the key.
- **Fundraising stalls.** Admins add, edit, close and reopen stalls on the
  Admin overview page (`/admin/stalls`). Customers only see open stalls: on
  (`active`) and not past `ends_on`. A stall that received money can't be
  deleted, only closed, so its ledger rows stay.

### Notifications (Phase 5)

- **Types and categories.** Every notification has a `type` (the event, such
  as `order_update` or `payout_approved`) and a `category` that groups types:
  account, orders, payments, deliveries, kitchen, reviews, payouts,
  announcements, admin. The list lives in `notifier.py`; `notify()` refuses a
  type that isn't in it. Migration 008 gives older rows a category from their
  title.
- **Preferences.** Each user sees the categories for their role, with an
  "In app" and an "Email" switch (`notification_preferences`; no row means the
  default). The card is on the customer Profile page, the rider Earnings page
  and the cafeteria Dashboard. Switching a category off in-app hides it from
  the list, the count and the live stream; nothing is deleted, so switching it
  back on shows it again. Account decisions are always on.
- **Event emails** go through the email outbox, so a request never waits for
  the mail server, and only after the change is saved:

  | Email | When | Category (can be switched off) |
  | --- | --- | --- |
  | Account approved / not approved | an admin decides an application | account (always on) |
  | Receipt | a wallet or card order is paid; a cash order is delivered | payments |
  | Refund | a paid order is cancelled (by anyone, or automatically) | payments |
  | Payout approved / not approved | an admin decides a rider's payout request | payouts |
  | Payment sent | an admin pays a cafeteria (to every account of that cafeteria) | payouts |

  Security emails (confirm email, password reset and changed) are always sent
  and are not part of these switches. Suspended accounts get no event emails.
- **Removing.** Removing a notification sent to you deletes it. Removing a
  broadcast to your role only hides it for you
  (`notification_reads.dismissed_at`).
- **Live updates.** The bell opens a Server-Sent Events stream and refreshes
  as soon as something changes; the 15-second polling stays as a fallback.
  Browsers can't send the `Authorization` header on a stream, so the page asks
  `POST /notifications/stream-ticket` for a 60-second ticket and opens
  `/notifications/stream?ticket=...`. A ticket only opens the stream and can't
  be used as a login token (and the other way round). A stream sends
  `notifications` events with `{unread, latestId}`, a keep-alive comment every
  15 s, and closes after `NOTIFY_STREAM_SECONDS` (default 300) or when the user
  is signed out; the page then gets a new ticket and reconnects. Changes made
  in the same API process arrive at once; changes from another process (for
  example `python background.py`) within `NOTIFY_STREAM_POLL_SECONDS`
  (default 3). Each open stream holds one server thread: `python app.py`
  handles that, and in production gunicorn runs with threads (`gunicorn.conf.py`,
  see `docs/deployment.md`). An idle stream holds no database connection.

### Analytics and courier performance (Phase 6)

- **Counted in MariaDB.** `/admin/stats`, `/cafeteria/stats`, `/courier/stats`
  and the new analytics endpoints add up with `GROUP BY`, `SUM` and `AVG`
  instead of loading every order into Python. Migration 009 adds the indexes
  they use. The older endpoints answer exactly the same shape as before.
- **Definitions** are at the top of `analytics.py`. In short: revenue is the
  total of orders that weren't cancelled; commission is what the ledger
  booked for those orders; prep time is accepted to ready; delivery time is
  the rider accepting to delivering; a delivery is **on time** within
  `deliveryTargetMinutes` (admin setting, default 30) of accepting; a **new
  customer** placed their first ever order in the period. Orders count in the
  period they were placed. Days and hours are campus time.
- **Acceptance rate** comes from `job_offers`: one row each time a rider
  accepts, declines or loses a job (not collected in time). Rate =
  accepted / (accepted + declined). Older jobs were copied in by migration 009.
- **Waste.** On the Menu page, "Waste 1" takes one portion off and records it
  as `waste` (API: `PATCH /cafeteria/inventory/<id>` with
  `{stock, stockReason: "waste"}`). Waste is counted apart from corrections.
  Sell-through is units sold / (stock at the start of the period + stock added).
- **Date filters** on every analytics endpoint and admin list:
  `?range=today|week|month|all` or `?from=2026-11-01&to=2026-11-30` (campus
  dates, both included). A bad date answers 400.
- **Paging** on `/admin/orders`, `/admin/users`, `/admin/logs`,
  `/admin/ledger`, `/admin/payouts` and `/admin/settlements`: `?limit=&offset=`.
  The answer is still a plain list; headers `X-Total-Count` and
  `X-Next-Offset` say how many match and where the next page starts. Without
  `limit` they return what they always did. Filters: orders `status`,
  `vendorId`, `courierId`, `customerId`; users `role`, `status`,
  `verification`; logs `level`.
- **CSV.** Add `?format=csv` to those lists, `/admin/finance/transactions`,
  `/admin/analytics` and `/admin/couriers/performance` for a spreadsheet of
  every matching row (up to 50,000), times in campus time. Cells that start
  like a formula are written as text. The Reports page has download buttons.
- **Where it shows:** Admin Reports (totals, trend, top items, times,
  cancellations, ratings by cafeteria, rider leaderboard, CSV), the cafeteria
  Dashboard (kitchen performance card, cleanliness and delivery ratings) and
  the rider Earnings page (performance card). In the browser demo (mock mode)
  these extra cards are hidden.

#### Card payments (PayHere)

`PAYMENT_GATEWAY=unavailable` (the default) switches online payments off: a
card order or online top-up is refused with 503 "Online payments aren't
available yet. Pay with your wallet or cash." and nothing is saved. Signed-in
users can read the mode at `GET /api/payments/config`.

`PAYMENT_GATEWAY=simulated` is for the test suite only (the app refuses it,
and treats it as `unavailable`, anywhere else): nothing is charged and card
orders and top-ups are paid at once, with `payments.provider = 'simulated'`.
The admin finance summary keeps simulated money out of its totals and shows it
apart as `testMoney`.

`PAYMENT_GATEWAY=payhere` takes real payments through
[PayHere](https://www.payhere.lk), which works in LKR with Sri Lankan cards:

1. Create a sandbox account at https://sandbox.payhere.lk, add your domain,
   and copy the Merchant ID and Merchant Secret into `.env`
   (`PAYHERE_MERCHANT_ID`, `PAYHERE_MERCHANT_SECRET`, `PAYHERE_SANDBOX=true`).
2. Set `API_PUBLIC_URL` to an address PayHere's servers can reach this API on
   (for local testing, a tunnel such as ngrok). It sends payment results to
   `API_PUBLIC_URL/api/payments/payhere/notify`.
3. Restart the API. A card checkout or top-up now answers with `pending` and a
   `checkout` form, and the app sends the browser to PayHere. The order (or
   top-up) is paid when PayHere's notification arrives with a valid signature
   and the right amount. Until then the kitchen isn't told about the order and
   can't accept it; if the payment fails, the order is cancelled and restocked;
   if nobody pays, the usual 20-minute auto-cancel applies.
4. Refunds of PayHere payments are sent from the PayHere merchant portal: the
   API records them in the ledger and notifies admins with the amount to send.

Without the merchant settings, card payments answer 503 and nothing is saved.
Never commit real merchant values.

### Joe, the AI assistant

Needs `GEMINI_API_KEY` in `.env` (and migration 010). Without it Joe is off and
everything else works. Full guide: [docs/joe-assistant.md](../docs/joe-assistant.md).

| Method and path | Who | What it does |
| --- | --- | --- |
| `GET /api/ai/status` | anyone | Is Joe on, languages, privacy notice version (and whether I accepted it) |
| `POST /api/ai/privacy/accept` | signed in | `{noticeVersion}` |
| `GET /api/ai/conversations` | signed in | My last 20 conversations |
| `POST /api/ai/conversations` | signed in | A new conversation (after the notice) |
| `GET /api/ai/conversations/<id>` | owner | Messages, cards rebuilt from the database |
| `DELETE /api/ai/conversations/<id>` | owner | Delete one (hard delete) |
| `DELETE /api/ai/conversations` | signed in | Delete all of mine |
| `POST /api/ai/conversations/<id>/messages` | owner | `{message, clientMessageId, page?}`: ask Joe |
| `GET /api/ai/suggestions` | signed in | Starter questions for my role |
| `POST /api/ai/messages/<id>/feedback` | owner | `{rating: up\|down, comment?}` |
| `GET /api/admin/ai/usage` | admin | Usage, errors, latency, tokens, cost estimate, feedback |
| `PATCH /api/admin/ai/settings` | admin | `{enabled}`: switch Joe on or off without a restart |

Errors carry a `code`: 428 `privacy_notice_required`, 409 `busy`, 429
`user_limit` / `platform_cap` (with `Retry-After`), 503 when Joe is off or
Gemini is failing.

## Database migrations

Schema changes go in numbered SQL files in `database/migrations/`, applied by
`migrate.py`. It records each file in the `schema_migrations` table, so every
migration runs once, in number order. It reads the same `backend/.env` as Flask.

```bash
cd backend
# 1. Back up first
mkdir -p ~/jeats-backups
mysqldump -h 127.0.0.1 -P 3307 -u root -p j_eats > ~/jeats-backups/j_eats_backup.sql  # outside the repository: dumps hold personal data
# 2. See what would run (changes nothing)
python migrate.py --status
# 3. Apply everything pending
python migrate.py
```

Run it against a copy instead of `.env`'s database with `DB_NAME=j_eats_copy python migrate.py`
(PowerShell: `$env:DB_NAME="j_eats_copy"; python migrate.py`).

On a database that already had migration 001 run by hand, the first run records
001 and 002 as applied without changing any data (both are safe to repeat), and
adds `campus_locations` (003).

If a migration fails, the runner records it as `failed` with the error (see
`--status`), runs nothing after it, and exits with code 1. MariaDB commits
`CREATE`/`ALTER` statements immediately, so statements before the error may
already have run. Fix the file and run `python migrate.py` again; it retries the
failed one and continues.

**Adding a migration**

1. Create `database/migrations/NNN_short_description.sql` with the next free
   three-digit number (e.g. `004_saved_addresses.sql`). The runner refuses
   duplicate numbers and other file names.
2. Write statements that are safe to run twice: `CREATE TABLE IF NOT EXISTS`,
   `ADD COLUMN IF NOT EXISTS`, `INSERT IGNORE`. No `DELIMITER` blocks.
3. Never edit a file after it has been applied anywhere. The runner stores a
   checksum and stops if an applied file changed; put the fix in a new file.
4. Add tests; the test database applies every migration automatically.

`database/schema.sql` stays the starting point for a fresh install (schema.sql,
seed.sql, then `python migrate.py`). Re-importing schema.sql drops the migrated
tables too, so run `python migrate.py` again afterwards.

## Tests

The tests build a throwaway database called `j_eats_test` from
`database/schema.sql`, `seed.sql` and every migration (applied with
`migrate.py`), and drop it afterwards. They refuse to use `j_eats`, so your
development data is never touched.

```bash
pip install -r requirements.txt -r requirements-dev.txt
TEST_DB_PORT=3307 TEST_DB_USER=root TEST_DB_PASSWORD= pytest
```

(On Windows PowerShell: `$env:TEST_DB_PORT=3307; pytest`.)

Settings: `TEST_DB_HOST` (default 127.0.0.1), `TEST_DB_PORT` (3307),
`TEST_DB_USER` (root), `TEST_DB_PASSWORD` (empty), `TEST_DB_NAME` (j_eats_test).
If no server is reachable every test is **skipped**, not passed: check the
summary line.

What they cover, besides each feature's own rules:

- `test_migrate.py`: the runner (run once, order, failures, duplicates, checksums).
- `test_contract.py`: every `lib/api` call has a Flask route; responses carry
  every required field of the TypeScript types in `lib/`; every protected route
  returns 401 without a token and 403 for the wrong role; writes through the API
  are in MariaDB and on the next read.
- `test_locations.py`: `GET /api/locations`.
- `test_customer_features.py`: dietary labels and filter, preferences and
  checkout warnings, saved addresses, service ratings and averages, one review
  per meal per order, fundraising stall admin.

### Continuous integration

`.github/workflows/backend-tests.yml` runs on every pull request and every push
to `main`. It starts MariaDB 10.11, installs the Python packages, builds a
`j_eats_ci` database from schema.sql + seed.sql, runs `python migrate.py` twice
(the second run must find nothing to do), then runs pytest. The job fails if
any test fails or is skipped. The CI database password is a throwaway value in
the workflow file; no real secrets are used.

## Writing queries

```python
from db import query, query_one, execute, transaction

items = query("SELECT * FROM menu_items WHERE vendor_id = %s", (vendor_id,))
user = query_one("SELECT * FROM users WHERE email = %s", (email,))

# Several writes that must all succeed or all fail:
with transaction() as tx:
    tx.execute("UPDATE ...", (...))
    tx.execute("INSERT ...", (...))
```

Always use `%s` placeholders for values, never f-strings. That keeps the app
safe from SQL injection.
