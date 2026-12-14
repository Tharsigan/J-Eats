# J-Eats knowledge base (audit, 13–14 December 2026)

This is the audited description of the J-Eats application as it is on `main`
at `ba34123` (merge of PR 76). It was written by reading the code, not the
screens: a feature is only called "implemented" when a backend route, the
database and a frontend page all exist and are wired together.

PR 77 (cancellation refunds, optional wallet, rider compensation) was open and
not merged while this was written. Where it would change a rule, the rule is
marked **(PR 77 pending)**.

Joe does not read this file at runtime. Joe's runtime knowledge is the set of
small, role-tagged files in `backend/assistant/knowledge/`, which are
summarised from this audit (see JOE-ARCHITECTURE.md §5).

## 1. What J-Eats is

J-Eats (Japura Eats) is the campus food ordering platform of the University of
Sri Jayewardenepura. Students and staff order from the campus cafeterias for
pickup or delivery; approved student riders deliver to campus locations;
cafeteria staff run their kitchens from a dashboard; J-Eats administrators
approve accounts and run the platform. Money is in Sri Lankan rupees (LKR).

- Frontend: Next.js (App Router) in `app/`, `components/`, `lib/`. It has two
  run modes: a browser mock database (`NEXT_PUBLIC_USE_MOCKS`, default on) and
  the live Flask API (per feature through `NEXT_PUBLIC_LIVE_FEATURES`).
- Backend: Flask in `backend/`, MariaDB/MySQL, JWT bearer tokens, a background
  worker (`background.py`) and a mail sender (`mailer.py`).
- Database: `database/schema.sql` plus migrations `001`–`030` (75 tables).

## 2. Roles

| Role (`users.role`) | Who | Workspace |
| --- | --- | --- |
| `customer` | students, academic staff, non-academic staff (`customer_sub_role`) | `/customer/*` |
| `courier` | approved student riders | `/courier/*` |
| `cafeteria` | staff of one cafeteria (`users.vendor_id`) | `/cafeteria/*` |
| `admin` | J-Eats administrators | `/admin/*` |

Access control is on the backend: `@require_role(...)` re-reads the user row on
every request, rejects suspended, unapproved or signed-out accounts, and
checks the role. Every query that returns personal data filters by the
signed-in user (`customer_id = me`, `courier_id = me`, `vendor_id = my
vendor`). A contract test checks every protected route answers 401 without a
token and 403 for each wrong role.

## 3. Pages

| Area | Pages |
| --- | --- |
| Public | `/`, `/explore`, `/explore/[canteen]`, `/food/[id]`, `/login/*`, `/register/*`, `/verify-email`, `/forgot-password`, `/reset-password` |
| Customer | `/customer/explore`, `/customer/explore/[canteen]`, `/customer/food/[id]`, `/customer/pre-orders` (cart and checkout), `/customer/orders`, `/customer/track`, `/customer/wallet`, `/customer/map`, `/customer/reviews`, `/customer/stalls`, `/customer/my-events`, `/customer/profile` |
| Rider | `/courier` (dashboard, Online switch), `/courier/jobs`, `/courier/navigate` (active delivery), `/courier/map`, `/courier/earnings`, `/courier/profile` |
| Cafeteria | `/cafeteria` (dashboard), `/cafeteria/orders`, `/cafeteria/queue`, `/cafeteria/menu`, `/cafeteria/earnings`, `/cafeteria/reviews`, `/cafeteria/promos`, `/cafeteria/promotions`, `/cafeteria/profile` |
| Admin | `/admin` (overview), `/admin/approvals`, `/admin/users`, `/admin/analytics` (Reports, includes Joe usage), `/admin/finance`, `/admin/ledger`, `/admin/refunds`, `/admin/complaints`, `/admin/delivery-problems`, `/admin/rider-fees`, `/admin/events`, `/admin/ads`, `/admin/logs`, `/admin/profile` |

## 4. Feature status

Legend: **Full** = fully implemented end to end; **Partial**; **UI-only**;
**Not built**; **Config** = implemented but needs external configuration.

| Feature | Status | Notes (where) |
| --- | --- | --- |
| Registration with ID documents, email confirmation, admin approval | Full | `routes/auth.py`, `routes/admin.py` |
| Sign-in, JWT, sign out everywhere, password reset, rate limits | Full | `auth.py` |
| Profile, avatars, saved delivery addresses, dietary preferences | Full | `routes/customer.py`, migration 025 |
| Menu, categories, dietary labels, allergens, ratings | Full | `catalog.py`, `routes/menu.py`, `diet.py` |
| Stock, low-stock alerts, auto-hide when sold out, opening stock | Full | `inventory.py` |
| Cafeteria opening hours, open/closed, live queue and wait | Full | `catalog.py`, `kitchen_queue.py` |
| Cart (one cafeteria per cart) | Full, browser-side | `lib/stores/cart.ts` (localStorage); the server re-prices on checkout |
| Checkout: pickup, delivery, pre-order, slots, promo codes | Full | `POST /api/orders` |
| Time-slot capacity ("Fully booked") | **Partial** | `GET /api/slots` shows 6 per slot as full, but `POST /api/orders` does not refuse a full slot |
| Wallet payments | Full | `finance.py` ledger with journals |
| Cash at the cafeteria counter (pickup), cash cutoff hour | Full | default 11:00 |
| Cash delivery with counter prepayment | Full | needs no wallet balance since PR 77 (the wallet is optional) |
| Card payments and online top-ups (PayHere) | **Config** | code and tests exist; `PAYMENT_GATEWAY=unavailable` by default |
| Counter top-ups confirmed by cafeteria staff | **Not built** | tables exist (migration 018) but no route or page uses them; wallet top-ups need a card gateway |
| Order lifecycle, kitchen steps, cancellation with fault and settlement | Full | `order_flow.py`, `settlement.py`, rider compensation in `charges.py` (PR 77) |
| Reorder a past order into the cart | Full | `routes/reorder.py` |
| Order tracking (status steps, queue position, ETA) | Full | `order_eta.py`, `/customer/track` |
| Live GPS rider tracking on a campus map | Full | `tracking.py`, migration 022; own order only, stops at delivery |
| Order chat between customer, rider and cafeteria | Full | `routes/chat.py`, migration 024 |
| Rider job board, automatic nearest-rider offers, admin manual assignment | Full | `dispatch.py` |
| Several deliveries at once (batching, route plan) | Full | `batching.py`, up to `max_active_jobs_per_rider` (hard max 10) |
| Rider cash fee, fee claims, payouts | Full | `rider_fee.py`, `routes/courier.py` |
| Delivery problems (rider cannot deliver) | Full | migration 017 |
| Customer complaints with evidence, admin resolution, complaint refunds | Full | `complaints.py`, migration 028 |
| Meal reviews (delivered orders only), delivery and cleanliness ratings | Full | `routes/menu.py`, `routes/customer.py` |
| Notifications (in-app, SSE live), email outbox, web push | Full, **Config** | email needs SMTP; push needs VAPID keys |
| Campus events (stalls, movies) with approval | Full | `routes/events.py` |
| Fundraising stalls with wallet donations | Full | `routes/stalls_admin.py`, `routes/wallet.py` |
| Cafeteria promo codes; Explore ads with admin approval; featured foods | Full | `routes/finance.py`, `routes/promotions.py` |
| Analytics (admin, cafeteria, rider performance), CSV export | Full | `analytics.py`, `routes/analytics.py` |
| Finance: ledger, reconciliation, settlements, refunds desk | Full | `routes/finance.py` |
| Joe AI assistant (read-only) | Full, **Config** | needs `GEMINI_API_KEY`; see §9 |
| Native mobile app | Not built | the web app is responsive |
| Deployment | Not built | runs locally; `docs/deployment.md` |

## 5. Business rules (from the code)

Ordering (`routes/orders.py`, `order_rules.py`, `catalog.py`):

- A cart holds one cafeteria. A customer may have at most **2 live orders**
  (placed through out for delivery); pre-orders for a later day don't count.
- Prices, stock, open hours and fees are read from the database at checkout;
  the browser's prices are never trusted.
- Slots: 08:30, 10:00, 11:30, 12:00, 12:30, 13:00, 13:30, 14:00, 15:00, 16:00,
  17:00, 18:00, 19:00. Same-day orders at least **30 minutes** before the
  slot; pre-orders and pay-at-the-cafeteria deliveries at least **60
  minutes**. A slot outside the cafeteria's hours is refused.
- Ordering can be paused by an admin (`ordering_open`); then every order is
  refused (423).
- Cash pickup closes at `cash_cutoff_hour` (11:00 by default) for same-day
  orders. Riders never collect food money.
- Cash delivery: one cafeteria, the food paid at that cafeteria's counter
  and confirmed by staff 30 minutes before the slot. No wallet balance is
  needed (PR 77: the wallet is optional and holds no guarantee).
- Delivery: the customer pays the rider fee in cash at the door. Fee per
  customer category and weather (normal/rain) from `delivery_fee_rates`; it is
  frozen on the order, and checkout sends `expectedFee` so a changed fee is
  refused (409) instead of charged silently.
- Wallet orders are paid at once (402 when the balance is below the food
  total).
- Order statuses: placed → accepted → preparing → ready → (out_for_delivery)
  → delivered, or cancelled. Only `order_flow.change_status` changes a status.
- Cancellation (PR 77): customers may cancel while placed or accepted, with a
  100% food refund; once preparing starts only the cafeteria or an admin can.
  A cafeteria cancel refunds 100% the way it was paid (cash back at the
  counter stays Refund pending until staff confirm). A cafeteria cancel after
  a rider accepted pays the rider 100% of the delivery fee from the
  cafeteria's balance (outstanding if short). Orders not accepted within 20
  minutes are cancelled and refunded automatically.
- Delivery handover: the customer tells the rider a 4-digit code; five wrong
  codes lock the handover.

Riders (`routes/courier.py`, `dispatch.py`, `batching.py`): Online switch;
automatic timed offers to the nearest eligible rider with a fresh GPS fix,
then the open board; a saved mobile number is needed to accept; accepted
jobs not collected within 15 minutes go back to the board; payouts are asked
for and approved by an admin.

Complaints (`complaints.py`): one of the customer's own orders, categories
missing item, wrong item, food quality, late delivery, rider conduct, refund
problem, payment problem, other; up to 3 evidence files; an admin
investigates and resolves or rejects with a reason. A refund only when the
cafeteria is at fault on a delivered order, at most the food paid less earlier
refunds, once per order, to the wallet.

## 6. Customer workflows

1. Browse Explore (cafeterias, queue and wait, ads, featured foods) → open a
   meal → add to cart (quantity, spice, notes).
2. Cart and checkout (`/customer/pre-orders`): fulfilment, slot, delivery
   location (saved address, campus drop-off point or a pin), promo code,
   payment method → `POST /api/orders` → Track Order.
3. Track (`/customer/track`): status steps, kitchen queue position, ETA, live
   rider map during delivery, handover code, chat.
4. My Orders: history, cancel (rules above), reorder, rate, report a problem.
5. Wallet: balance, history, card top-ups (when a gateway is on), refunds list.

## 7. Rider workflows

Go online → receive an offer or take a job from the board → pick up at the
counter (counter number check when holding several orders) → navigate (route
plan for batches) → complete with the customer's handover code → earnings in
the wallet → ask for a payout. Report a delivery problem or a fee the customer
didn't pay.

## 8. Cafeteria and admin workflows

Cafeteria: accept, prepare, mark ready, hand over (`POST
/api/cafeteria/orders/<id>/status` moves one step), reject with a reason,
confirm counter payments, manage menu and stock, walk-in
queue slider, promo codes, ads, featured foods, earnings and analytics.

Admin: approvals, users, live orders (status, cancel with fault, assign
rider), settings (fees, cash cutoff, ordering switch, timings, rider
capacity, rain mode), finance (ledger, reconciliation, settlements, payouts,
refunds), complaints, delivery problems, fee claims, events, ads, logs,
analytics and Joe usage, Joe on/off switch.

## 9. The existing Joe (before Joe 2.0)

Joe 1 (docs/joe-assistant.md) is a well-built **read-only** assistant:
Gemini function calling with 16 read-only tools, an answer contract that fills
every price and status from MariaDB, BM25 search over 14 knowledge files,
redaction, per-user and platform limits, an admin kill switch and usage
dashboard, 66 tests with a fake Gemini, and a real-model evaluation script.

Gaps found by this audit:

- No actions at all (no cart, order, complaint, rider or kitchen actions).
- Admins have no data tools; cafeterias only a kitchen summary; riders cannot
  list available jobs.
- Knowledge files are stale (last verified 9 Dec): they say there is no live
  GPS and that riders take one job at a time; they lack complaints, reorder,
  ads, featured foods and batching.
- Free-tier risk: limits count messages, not Gemini calls (a message makes 2–4
  calls); defaults allow 3,000 messages a day while the free tier allows about
  15 requests a minute for Flash-Lite and an unpublished daily cap.
- Every message calls Gemini, including "hi" and "what's my balance".
- When Gemini fails, Joe answers nothing (503).
- No page awareness beyond the path string; no welcome experience; no
  character art (there is no Joe image in the repository or the local
  project folder).
- History drops older exchanges without a summary.
