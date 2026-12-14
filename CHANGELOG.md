# Change log

All notable changes to J Eats (Japura Eats). Dates are merge dates on
`main`. Pull request numbers refer to
[github.com/Tharsigan/J-Eats](https://github.com/Tharsigan/J-Eats/pulls?q=is%3Apr+is%3Amerged).

The proposal's "Important notice" asks that every change from the approved
proposal is documented. Those changes are listed under
[Changes from the proposal](#changes-from-the-proposal) at the end.

## [Unreleased]

### Added (payment receipts, 14 Dec 2026)
- **Professional receipts: download as PDF and print.** Every paid order has a branded J-Eats receipt (official
  logo, receipt number, order ID, payment reference, PayHere payment ID or counter receipt where there is one,
  payment date, customer, cafeteria, items with quantities and prices, subtotal, delivery fee, discount, total
  paid, method, status, thank-you note) in LKR. **Download Receipt** saves an A4 PDF named
  `JEats_Receipt_<order>.pdf`; **Print Receipt** opens the print dialog and prints only the receipt.
- **Payment success page** (`/customer/payment/complete`): PayHere's return page and the landing page after a
  wallet checkout. It only shows "Payment successful" once the API reports the payment recorded (for PayHere,
  after the signed notification), and waits and checks again until then.
- **Receipts from order history and order details**, at `/customer/receipt?id=<order>`. Cash orders get an
  order receipt marked "Awaiting counter payment" / "Payment due on pickup" until the cafeteria records the
  payment; they are never shown as paid before that.
- **Secure retrieval:** `GET /api/orders/<id>/receipt-data` (backend/receipts.py) builds the receipt from the
  database only, for the order's own customer or an admin (everyone else, cafeterias and riders included, gets
  404). The receipt number is fixed per order (RC-1045 for JE-1045), so repeated downloads match. A receipt
  never changes a payment; the payments table stays the source of truth. The customer's email is masked.

### Added (Joe voice input, 14 Dec 2026)
- **Talk to Joe.** A mic in Joe's message box records up to a minute (red dot, live waveform, timer, Stop and
  Cancel), then Joe writes the words into the box after anything already typed. Nothing is sent until you
  press Send. English, Tamil and Tamil-English mixes are kept as spoken, never translated. Clear messages and
  Retry for a blocked microphone, silence, a busy service or a lost connection.
- `POST /api/ai/transcribe` uses the existing Gemini key on the server only, checks type, size, length,
  sign-in and per-person limits, and keeps no audio. Tamil has its own provider switch
  (`AI_TRANSCRIBE_TAMIL_PROVIDER`) because gemini-transcribe-1 does not list Tamil; a real-audio check
  (`evals/run_voice_eval.py`) found gemini-transcribe-1 best for English and Tamil, with the chat model as
  fallback.

### Added (Joe the mascot, 14 Dec 2026)
- **Joe has his official look.** The approved mascot (white robot chef, green hat, blue J-Eats apron) replaces
  the placeholder drawing in the chat button, chat header, welcome screen and typing indicator, with a live
  glowing face for nine moods: idle, welcome, thinking, talking, happy, celebrating, recommending, confused and
  error. Light CSS motion that stops for reduced-motion users; two small images (about 80 KB together).
- **Joe on the Home page.** Signed-in customers see a Joe card with three quick asks (find food, place an
  order, track my order) that open the chat, and the Joe button now also appears on Home.

### Added (Joe 2.0, the role-aware assistant, 14 Dec 2026)
- **Joe can do things, with your confirmation.** Customers can have Joe prepare an order, add food to the cart
  or report a problem with an order; riders can accept, decline, hand back or pick up a job; cafeteria staff
  can move an order to its next kitchen step. Joe shows an editable card (quantities, pickup or delivery, slot,
  payment, destination) with the server's prices and checks, and nothing happens until the user presses
  Confirm. Confirm runs the normal J-Eats route as the user and checks the result in the database before Joe
  reports the order id and status. Every action is logged (`ai_actions`, migration 032).
- **Role tools.** Riders ask about open jobs, current deliveries and history; cafeteria staff about incoming
  orders, sales and menu status; admins about platform stats, live operations, deliveries, open issues and user
  activity (aggregates only).
- **Free-tier friendly.** Common questions in English and Tamil are answered without an AI call, Gemini calls
  are metered per minute and per day, a fallback model can be set, and when Gemini is busy or down Joe answers
  in basic mode instead of failing. Admin › Reports shows Gemini calls against the limits and answers by mode.
- **Page-aware widget.** An animated Joe (idle, greeting, thinking, talking, happy, worried), a greeting and
  suggestions for the page that is open, and cards for stats, jobs and kitchen orders. Only Joe's own panel
  changed; the rest of the app looks the same.
- **Knowledge refresh.** Help files corrected against the code (live tracking, refunds, complaints, cash
  rules, rider batching) and five new ones; `evals/knowledge_freshness.py` lists files that need review.

### Changed (cancellations, refunds, optional wallet, rider compensation, 13 Dec 2026)
- **Customer cancellation: 100% refund, only before preparation.** A customer can cancel while the order is
  placed or accepted (acceptance alone does not stop it); once the kitchen presses Start preparing it is refused
  on the server with "Your cafeteria has started preparing your food. Orders cannot be cancelled once food
  preparation has started." The old rule (the cafeteria kept 50% after accepting) is removed for every new cancel;
  cancels already settled under it keep their records and are shown as they were.
- **Cafeteria cancellation: 100% food refund** by the way it was paid: wallet credit, card refund, or cash handed
  back at the counter. A cash refund stays Refund pending until cafeteria staff confirm the handover; it is never
  credited to the wallet. The handover records who, when, the amount and a reference (`CASH-…` when none is typed).
- **The wallet is optional.** No order (wallet, card or COD, any customer type) needs a wallet balance, and nothing
  is held in the wallet for the rider's fee (this replaces decision D4 and the planned rule R1). A wallet-paid order
  needs only its food. Cash-on-delivery no longer waits for wallet top-ups (decision D1 removed).
- **Rider cancellation compensation: one rule, 100% of the delivery fee.** When a cafeteria cancels an order after
  a rider accepted the delivery, the cafeteria pays the rider 100% of that order's saved delivery fee
  (`config.CAFETERIA_CANCELLATION_RIDER_COMPENSATION_PERCENTAGE = 100`) from its J Eats balance straight into the
  rider's wallet, in the same journal as the cancel (once only). Nothing is owed for a customer's own cancel (only
  allowed before preparation) or for any cancel before a rider accepted. The customer is never charged for a
  cafeteria's cancel and J Eats pays nothing by default. If the cafeteria's balance is below the fee, nothing moves
  (no partial payment, no money created): an outstanding liability is recorded, the admins and the cafeteria are
  told, the rider sees it pending, and an admin settles it later from the cafeteria's balance (once enough) or as
  cash the cafeteria paid (with a reference). An admin cancel after a rider accepted follows the responsibility the
  admin records: cafeteria as above, customer an outstanding charge (confirmed, then collected in cash with a
  reference or from money already in the wallet; never taken on its own), system nothing. Admin › Rider charges
  lists every compensation with order, cafeteria, rider, fee, compensation, cafeteria debit and rider credit status,
  reason, transaction reference and time (`GET /api/admin/rider-compensations`). Unpaid cash fees at the door use
  the same review flow. Every step is in an audit trail (migration 031, `rider_fee_claim_actions`).

### Added (reorder, multi-delivery riders, cafeteria promotions, 13 Dec 2026)
- **Reorder (customers).** Delivered and cancelled orders in My Orders have a Reorder button. It opens the
  original items at today's names, photos and prices (unavailable or discontinued ones are marked), lets the
  customer change amounts, remove items and add more from the same canteen, then puts them in the normal cart.
  Nothing is ordered until the customer checks out. The server checks ownership, availability, stock, limits
  and prices (`GET/POST /api/orders/<id>/reorder`).
- **Riders carry up to 10 deliveries** (`max_active_jobs_per_rider`, now 10 by default, capped at 10).
  Accepting is locked per rider so two accepts can't pass the limit. Automatic offers only add an order to a
  rider whose current orders fit with it (same or nearby counter, ready around the same time, small detour);
  riders already carrying collected food get no new offers. The rider dashboard shows N/10, the deliveries
  grouped by pickup, ETAs and a recommended stop order (`GET /api/courier/deliveries`). Every order keeps its
  own pickup, handover code, status and money; with several bags from one counter the rider enters each
  order's counter number. Customers see only how many stops come before theirs, never other customers.
- **Explore Foods ads (cafeterias, admin approval).** A cafeteria asks for a 24-hour 16:9 banner at least
  24 hours ahead, one request a day. Admins approve or reject it on the new Admin › Explore Ads page; approved
  ads show in a carousel on Explore Food and disappear by themselves after 24 hours.
- **Featured foods (cafeterias).** Up to 3 of a cafeteria's own foods at the top of its canteen page, with an
  optional 4:3 photo, no approval. A food that becomes unavailable or sells out is hidden until it's back.

### Changed (pre-order timing and pay-at-the-cafeteria delivery, 13 Dec 2026)
- **Ordering lead:** pre-orders and Cash on Delivery (food paid at the cafeteria counter) must be placed at
  least 60 minutes before their slot (12:00 slot: order by 11:00); other orders keep 30 minutes. Past dates,
  a later day without Pre-order, and a pre-order or cash delivery without a slot are refused by the API.
- **Counter payment deadline** is now 30 minutes before the slot (was an hour): 11:00 order, pay at the
  counter until 11:30, delivery 12:00. Unverified orders are cancelled automatically then; the payment is
  closed as "expired", stock goes back once, and the wallet's rider-fee hold ends.
- **Payment gate on every kitchen step:** accept, start preparing, ready, out for delivery and delivered are
  all refused (also for admins and direct API calls) while a cash delivery order's counter payment is not
  verified, or was rejected. A paid cash delivery order goes into the kitchen when its slot's preparation
  window (60 minutes before) opens, like a pre-order.
- **Timing rules in one place:** `backend/config.py` (`SLOT_LEAD_MINUTES`, `SAME_DAY_SLOT_LEAD_MINUTES`,
  `DIRECT_PAY_LEAD_MINUTES`, `PREP_LEAD_MINUTES`), mirrored by `lib/orderTiming.ts`.
- **Screens (wording and one tab only):** checkout and order tracking say "Cash on Delivery · pay at the
  cafeteria counter", name the cafeteria and where it is, the deadline, and that the kitchen starts only after
  payment. The cafeteria Orders page has a **Counter payments** tab split into Awaiting payment, Verified and
  Expired / rejected, with the customer, the deadline and the receipt and amount fields.

### Changed (faster GPS location, 13 Dec 2026)
- **One shared GPS service** (`lib/geolocation.ts`) replaces the five separate `navigator.geolocation` calls.
  The rider dashboard's presence and an active delivery now share one high-accuracy watch instead of running
  two; "I'm at the counter / I've arrived" and the customer's "Share my location" reuse a precise fix from
  the last few seconds instead of asking the GPS again. Approximate positions are never sent as arrival proof.
- **Current location at checkout is progressive:** a recent or approximate position first (usually under a
  second, shown as the blue dot and used when within 150 m), then a precise one that glides the drop-off pin
  into place. Status lines: "Loading approximate location…", "Improving location accuracy…", "Location
  acquired (±N m)", "Unable to retrieve your location". It gives up after 20 s at most, and picking a spot on
  the map or by search stops GPS from moving it.
- **Rider presence sends less:** standing still, every 60 s instead of 30 s (inside the 2-minute freshness
  window); a failed send retries after 10 s. A short GPS gap keeps "Location on" / "Sharing location".
- **Map:** the MapLibre library and the basemap start loading at once, alongside the campus data instead of
  after it; the campus data is fetched once for all maps on a page (reused for a minute); the map no longer
  re-renders or re-lays-out its labels for unrelated status changes.

### Added (system audit: dispatch, complaints, ratings, ETA, analytics, 13 Dec 2026)
- **Automatic rider assignment.** A new delivery job is offered to the nearest eligible rider (Online, fresh
  GPS fix, no other order, within 3 km, ranked by distance plus workload) for 60 seconds; only that rider sees
  it. Declining, letting it expire or going Offline passes it on; after 3 offers or with nobody eligible it goes
  to the open board as before. Admins can assign a rider by hand from Live orders and change the settings.
  Migration `027_auto_dispatch.sql`. Riders see "Offered to you · Ns left" on the job card.
- **Customer complaints.** "Report a problem" on My Orders (category, description, optional amount, up to 3
  photos); an admin Complaints page with filters, replies, internal notes, investigate / resolve / reject and CSV;
  cafeterias see complaints about their orders. Migration `028_complaints_refunds.sql`.
- **Complaint refunds (approved rule):** only when the admin finds the cafeteria at fault on a delivered order,
  up to the food paid minus earlier refunds, once per order; paid to the customer's wallet and taken from the
  cafeteria's J Eats balance in one balanced ledger journal. Customers can see their refund history.
- **Review moderation:** admins can remove a meal review with a reason; the item's average is recomputed.
- **Analytics:** comparison with the previous period, registrations, repeat customers, rider supply and
  acceptance (expired offers count), refunds and what cafeterias are owed, complaints, live operations, and two
  new CSV downloads (summary vs previous period, riders).

### Added (rider assignment visible to admins, 13 Dec 2026)
- **System Settings has an "Automatic rider assignment" card:** switch it on or off, set the seconds a rider has to
  accept, how many riders are asked in turn, the furthest distance and how fresh a location must be, and see which
  jobs are being offered now and how many wait on the open board.
- **The admin overview no longer says matching is "schematic"** (that text predated automatic assignment): it shows
  "Rider assignment: Automatic" (or "Job board only" when switched off). Live orders shows who a job is offered to.

### Added (rider location and browser demo, 13 Dec 2026)
- **Rider location status.** The rider dashboard says whether location is on (with accuracy), needs permission
  (with a "Turn on location" button), is blocked (with how to allow it), has no GPS fix, wasn't used (outside
  campus or too inaccurate) or is more than 2 minutes old (automatic offers paused). The open board always works.
- **Browser demo: simulated GPS.** Automatic assignment, the live tracking map (customer, rider, canteen) and the
  ETA bar now work in the browser demo. Riders walk the real campus paths at walking pace; everything is labelled
  "Simulated GPS (browser demo)". The server refuses any position marked simulated.
- **Browser demo: complaints and manual assignment.** Report a problem, complaint history, admin investigate,
  reply, internal notes, resolve (with the same cafeteria-funded wallet refund rule) and reject all work on demo
  data, and admins can assign a rider by hand.

### Fixed (same audit)
- Meal reviews needed no purchase; now a review needs a delivered order with that item, once per order and item.
- The delivery ETA treated any assigned rider as already at the counter. It now adds the rider's travel to the
  cafeteria (live position when fresh, else the rider's vehicle speed) and returns ready, pickup and arrival times.

### Unchanged on purpose
- PayHere online payment remains **pending deployment and not operational**. Cash is paid only at the cafeteria
  counter; riders never collect the food payment. Cancellation refunds, rider compensation and settlement rules
  are as approved. No screen was redesigned; new controls reuse existing components.

### Added (order cancellation and hideable bars, 13 Dec 2026)
- **Cancel an order from every account.** Customers get a clear red "Cancel" on each order they can still
  cancel (My Orders list and the tracking page), with a dialog that shows the refund first. The rules are the
  existing ones: full refund before the kitchen accepts, 50% of the food back after it accepts, no customer
  cancel once cooking starts. Cafeterias get "Decline order" / "Cancel order" up to "Ready", and **must give a
  reason** (ready-made reasons or their own); the API refuses a cancel without one (400). J Eats support can
  cancel any live order from the admin dashboard's Live orders, choosing who caused it.
- **Customers see who cancelled and why** ("Central Canteen cancelled: An item is sold out") in My Orders, on
  the tracking page and in the notification. Orders now carry `cancelledBy` (customer, cafeteria, admin, system).
- **Hide the bottom bars.** Every ETA bar and the View cart bar has an X; hidden bars stay hidden on every page
  (tracking page included) until "Show hidden bars" is tapped. The cart bar comes back when the cart changes.
- **The bars no longer cover the footer or leave blank space under it.** They float at the bottom while you
  scroll and come to rest just above the footer, on every page and account.
- **Live map:** one place shows one thing. A place with a pin (canteen, drop-off) no longer gets a second name
  label, and a repeated name shows once. "Hide names" clears all place names, and the map credit starts folded.

### Changed (live tracking map, 13 Dec 2026)
- **The live tracking map is a real street map now:** building outlines and water around campus
  (`public/campus-basemap.json`, OpenStreetMap via Overture), roads by class, and Uber-style light and dark
  themes. The green campus fill and the dashed green outline are gone.
- **Every place on the university map is named** on the live map (all 41: canteens, Torch, the hostels,
  FMSC, courts...), thinned out by importance so names never overlap.
- **The trip for each role:** the rider sees the canteen first and then the drop-off; the customer sees the
  rider heading to the canteen and then to them, with trip steps; the canteen's "Riders arriving" has a
  live map. Every canteen's pin comes from its spot on the university campus map unless an admin has set
  a point. Plan and review: `docs/live-tracking/LIVE_MAP_REBUILD_PLAN.md`.

### Fixed (Home offers and the account button, 13 Dec 2026)
- **Home offers come from cafeterias only:** the hardcoded FIRSTBITE and CAMPUSCREW cards (old J Eats codes
  that checkout already refused) are gone. Home lists the codes cafeterias created that work right now, from
  the new public `GET /api/promos`, and hides the section when there are none.
- **Same account button on every page:** Home and the public Explore Food showed a "Workspace" button while
  customer pages showed the user's avatar, name and "Student account". Both headers now use one account menu,
  and Explore Food from Home takes signed-in students to `/customer/explore`.

### Added (order alerts, ETA bar, cart bar and canteen rules, 13 Dec 2026)
- **Phone notifications (Web Push):** every in-app notification a user has switched on is also pushed to
  the phones and browsers where they tapped "Turn on" (customers and riders get a one-tap card under the
  header; Profile has a switch). Off until `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` are set (`python
  push.py --keys`) and migration 026 has run. iPhones need J Eats added to the Home Screen (iOS 16.4+).
  Signing out removes the account's devices. No email is involved.
- **Live order bar with an arrival window:** every customer page shows "Arriving 12:30 – 12:42" (or
  "Ready ..." for pickup) for each live order, worked out from the kitchen queue, the food's prep time, the
  rider pickup and the walk, held to the order's slot and narrowing as the order moves on
  (`backend/order_eta.py`, `GET /api/orders/live`; `lib/eta.ts` for the demo).
- **Activity popups:** a new notification pops up on whatever page the user is on (order updates, the
  rider's or customer's messages, cancellations, drop-off changes); tapping opens the order or chat. Chat
  alerts are now spaced 30 seconds apart instead of 2 minutes.
- **View cart bar:** once the cart has food, a "View cart · N items" bar stays at the bottom of every page
  until sign-out (the cart is now cleared on sign-out).

### Changed (13 Dec 2026)
- **A cart holds one canteen.** Adding food from another canteen asks to go to the cart or start a new
  cart; the API refuses a mixed cart (400) instead of splitting it into one order per canteen.
- **At most two live orders per customer** (from any canteens). A third is refused (409) until one is
  delivered, collected or cancelled; pre-orders for a later day don't count until their day.

### Changed (order tracking map, 12 Dec 2026)
- **The tracking page's "Campus pickup" / "Campus drop-off" card now shows the live campus map** (the same
  MapLibre map as live delivery tracking) instead of the old schematic drawing. Pickup orders pin the canteen
  when its position is verified, and say so when it isn't. The browser demo reads `public/campus-geo.json`,
  a static export of the real OpenStreetMap campus data (`python backend/campus_geo.py --export-public
  public/campus-geo.json`; a test fails if it goes stale). It holds geography only, never a rider or
  customer position, so live rider tracking still needs the J Eats server. The schematic `CampusRoute`
  component is removed; the illustrated campus map is unchanged.

### Fixed and added (cafeteria account, 12 Dec 2026)
- **Menu Management:** "Edit details" for name, category, description, price, max per order, prep time,
  allergens, low-stock alert level and morning opening stock (the API already accepted these; the page
  didn't offer them). "Stock history" per item (sales, restocks, waste, cancellations). Filters for low
  stock, sold out and hidden; items hidden automatically while sold out say so. The stock buttons stay
  together on phones.
- **Orders:** search by order number, pickup number, customer or food; a Pre-orders lane; spice is only
  shown when it isn't the default medium; 12-hour slot times; ready pickups say which pickup number to
  check before handing over.
- **New Profile page** (counter location, operator name and contact number, password, notification
  settings) and **Reviews page** (every review of the cafeteria's food, filters, per-item averages), in the
  sidebar and the account menu.
- **Dashboard:** stock alerts list only items at or below their own alert level (not just the four lowest);
  link to all reviews. Notification settings moved to Profile.
- **Analytics:** "Queue cleared" now broadcasts 0 (it only moved the slider); no "busiest hour 08:00"
  without orders; the peak-hour charts cover 6 AM to 8 PM (a cafeteria's whole possible day), not 8 AM to 5 PM.
- **`demo_canteens.py`** no longer crashes after setup ("Working outside of application context"), and
  foods without their own photo get a close bundled one (bun, kottu, rice) instead of a salad bowl.
- `GET /api/cafeteria/menu` also returns `lowStockThreshold`, `dailyOpeningStock` and `autoHidden`.

### Added (rider account, 12 Dec 2026)
- **Rider campus map** (`/courier/map`, "Map" in the rider tab bar): the same illustrated map and ten canteens
  customers see, with each canteen's hours, queue and how many open jobs it has, and "Show pickup" /
  "Show drop-off" for the active delivery. A canteen list under the map.
- **Campus map on the active delivery**, opened on the pickup canteen and moving to the drop-off after pickup.
  Works with or without live GPS; the old schematic route is gone.
- **Rider profile** (`/courier/profile`, also from the account menu): name, delivery mobile, password,
  notifications, delivery rating.
- Rider dashboard shows a campus map preview and how many canteens are open.

### Fixed (rider account)
- Earnings explains fees customers paid in cash (counted in earnings, not in the wallet) instead of
  "No earnings yet" next to a non-zero total.
- Delivery Jobs shows real distances ("Distance not known yet" instead of "0 m") and whether an open job is
  being prepared or ready.
- Out-of-date copy: "Live GPS matching is not connected", made-up walking directions, "Weekly settlement · demo"
  on the real server.

### Added (live delivery tracking, Phases 2–6, 12 Dec 2026)
- **Live rider location on campus.** Riders can share their GPS while a delivery is theirs (optional,
  with a consent notice, pause and stop). Customers see the rider on a live map with the route along
  campus paths and an ETA; positions are shown only on campus and only while fresh ("delayed" and
  "signal lost" states instead of a stale marker). Raw points are deleted after 7 days.
- **The map needs no tile server.** `components/tracking/TrackingMap.tsx` (MapLibre GL 5) draws the campus
  from J Eats' own OpenStreetMap-derived data (`GET /api/campus/geo`), in light and dark. An optional
  basemap style can be set with `NEXT_PUBLIC_MAP_STYLE_URL`. The illustrated campus map is unchanged.
- **Choosing the delivery spot.** Checkout has three options: current location (the default), set on map
  and search on map (campus buildings and drop-off points). The server checks every spot (on campus, not
  restricted) and moves it to a drop-off point within 60 m or onto the nearest path, so riders always get
  a reachable point. The customer can change the spot until the rider collects the food.
- **Call and chat.** The customer can call the current rider (number shown only to that customer, each
  view logged) and chat with them. Chat refuses handover codes, card numbers and passwords, opens when
  a rider accepts, and turns read-only 30 minutes after delivery. Bodies are wiped after 30 days.
- **One live stream per page.** `GET /api/live` (Server-Sent Events, single-use 60 s ticket) carries
  tracking, chat and notification updates. One small poll per API process (`live_hub.py`) wakes the
  streams; no stream holds a database connection, and no Redis or WebSockets are needed.
- **Cafeteria "Riders arriving" strip.** Shows riders heading to the counter and their ETA, never where
  the food goes afterwards.
- **Early dispatch.** Delivery jobs open while the kitchen is preparing (`platform_settings.job_open_status`,
  default `preparing`; `ready` restores the old timing). Pickup still waits for "ready". The 15-minute
  "not collected" timer starts when the food is ready, never while the rider waits at the counter.
- **No rider alert.** A ready order without a rider after 10 minutes tells the canteen and the admins once.
- **Riders can release a job before pickup** ("Can't do this job"); it goes back to the other riders.

### Changed (live tracking)
- Riders need a Sri Lankan mobile number (`require_rider_phone`): asked at sign-up, editable on the rider
  dashboard, and required before accepting a job (409 `phone_required`). Stored as `+94...`.
- Open jobs on the job board no longer show who ordered or their notes; the rider sees them after accepting.
- Job distances are real path lengths when both ends have verified coordinates, otherwise 0 and shown as
  "not known yet". The random demo distance is gone.
- **GPS never decides payment or delivery.** Arrival (by geofence or button) only informs; only the
  handover code completes a delivery. No order status, transition or money table changed.
- Migrations 021–024 (campus coordinates, tracking sessions and points, rider contact settings, chat).

### Changed (production safety, live tracking Phase 0, 12 Dec 2026)
- **Debug is off by default.** `FLASK_DEBUG` must be set to `true` for development (it already is in
  `backend/.env.example`). With debug off the API refuses to start without a 32+ character `JWT_SECRET`,
  so production can no longer fall back to a random secret per worker.
- Production runs as three processes (`backend/Procfile`): gunicorn with threads (`gunicorn.conf.py`,
  entry point `wsgi:app`), `python background.py` and `python mailer.py`. gunicorn never started the
  background jobs or the email sender, so auto-cancel, job reopening, reminders and emails did not run
  under it. `python app.py` is unchanged for development. See `docs/deployment.md`.
- Migration 020 adds `worker_heartbeats`; `GET /api/health/live` answers 503 when the background jobs or
  the email sender haven't run within `WORKER_STALE_SECONDS` (300).
- The live notification stream no longer holds a database connection while it waits (it borrows one
  for each check), so open tabs can't exhaust MariaDB's connections.
- `PROXY_FIX_HOPS` (default 0) makes rate limits use the real client address behind the hosting
  provider's proxy; `HSTS_ENABLED` adds HSTS.
- Security headers on API responses and pages; the pages' Content-Security-Policy is report-only for
  now. Sign-in cookies are `Secure` over HTTPS.
- `JEATS_REQUIRE_LIVE_API=true` makes a frontend build fail if mock mode would be on.
- Frontend CI (lint, unit tests, production build, type-check, mock guard).
- `.gitignore` ignores database dumps (`*.sql` outside `database/`); backup instructions now write them
  outside the repository.
- The live GPS tracking specification is in `docs/live-tracking/`.

### Fixed (admin-approved cafeterias, 12 Dec 2026)
- `demo_canteens.py` no longer hides cafeterias an admin approved. It only retires the five old
  demo cafeterias from `seed.sql` and leftover "E2E Cafe" test cafeterias. Running it again brings
  back any admin-approved cafeteria an earlier run hid (listing, menu items and sign-in).

### Added (two more demo canteens, 12 Dec 2026)
- `demo_canteens.py` adds StartupHub Grind Cafe (`grindcafe`) and Hela Bojuna Canteen
  (`helabojuna`), password `demo123`. Grind Cafe has Suziko's buns, sandwiches, ice cream, rolls and
  teas at Rs. 10 less, without the South Indian dishes, plus a plain bun, milk tea and coffee; it opens 3 PM to 7 PM by default. Hela
  Bojuna has Open Canteen's menu at Rs. 20 more per item. 127 menu items in all. Run
  `python demo_canteens.py` again to add them; existing canteens are left as they are.

### Added (eight demo canteens, 11 Dec 2026)
- Migration 019 adds `vendors.archived_at`: a retired cafeteria is hidden from the cafeteria list,
  the menu, related items and Joe, but its orders, payments and ledger rows are kept.
- `backend/demo_canteens.py` sets up Open Canteen, Raahula Canteen, Aluth Kalekade Canteen, Gym
  Canteen, Sky Canteen, Walla Canteen, Suziko and Green Cafe Canteen: one cafeteria account each
  (username such as `opencanteen`, password `demo123`, Werkzeug hash), 100 menu items with prices in
  LKR and bundled food photos (`public/images/menu/`). It retires every other cafeteria and suspends
  its sign-in (kept while it still has open orders). Safe to run again; never writes a money table.
- Food filters gain Kottu, South Indian and Buns; the cafeteria's new-item form offers the new
  categories.

### Approved business rules (owner's decisions, 11 Dec 2026; replace D4 and parts of D1 and PR #33)
Recorded here before they are built, phase by phase. Until each phase ships, the app keeps its
current behaviour.
- R1 Every delivery order, whatever the payment method, reserves its rider fee (the fee saved on the
  order, rain rate included) in the customer's wallet until 24 hours after delivery. Reserved money
  can't be spent. The guarantee is never waived, including while online payments are off.
- R2 Customers can top up their wallet in cash at an authorised cafeteria counter. Staff record the
  exact amount and receipt against the customer's one-time code, with their own name; every top-up
  is in the ledger. Rs. 20 to Rs. 5,000 a top-up and Rs. 10,000 a customer a day (Asia/Colombo),
  admin-editable. Reversed top-ups still count toward the day's limit.
- R3 Food refunds: 100% if cancelled before the kitchen accepts; after it accepts, a customer-caused
  cancel refunds 50% and the cafeteria keeps 50%; cafeteria- or system-caused cancels refund 100%.
- R4 Once a rider has accepted the job, any cancel pays the rider the full saved fee: from the
  customer's guarantee if the customer caused it, otherwise from the payer an admin chooses (R8):
  the customer or the cafeteria.
- R5 Delivery jobs open when the kitchen accepts the order.
- R6 Customers can't cancel a cash-delivery order once the cafeteria has verified its payment.
- R7 Cash-delivery orders must be placed at least 60 minutes before the delivery slot, and the
  cafeteria must verify the full food payment at least 30 minutes before it; an order still unverified
  at that deadline is cancelled automatically. The kitchen can't accept it until payment is verified.
  The same rules apply when an unverified order is rescheduled. Times are Asia/Colombo (for a 2:00 PM
  slot: order by 1:00 PM, verified by 1:30 PM). Orders placed before this change keep their deadline.
- R8 J Eats never pays a rider from money it doesn't hold. The chosen payer, reason, amount and admin
  are recorded; compensation is paid only when the money moves, otherwise a pending claim is opened.
- R9 Non-academic staff keep a fixed, admin-editable rate; no rider-chosen fees.
- R10 Card refunds are recorded as owed until the gateway refund is confirmed; failed refunds stay
  owed, and only a failed card refund may be sent to the wallet instead.
- R11 Existing records and orders placed earlier keep their behaviour.
- U10 The kitchen must accept within 20 minutes of the order becoming acceptable (payment, or for a
  scheduled order the time it becomes eligible), and never later than the slot. Cash-delivery orders
  verified before this change keep the slot as their deadline.

### Added (payment rules, phase 1: schema, 11 Dec 2026)
- Migration 018 adds the structure the rules above need: the guarantee, cash-delivery deadline and
  kitchen deadline saved on each order; idempotent checkout requests; counter top-up codes and staff
  confirmations; top-up limits; the payer an admin chose for rider compensation; settlement
  direction (to or from a cafeteria); and how a refund was settled. Nothing uses them yet. No
  balance, ledger row or order is changed, and earlier orders keep their wallet hold exactly.

### Added (delivery pricing and rider reports, plan revision 4, 11 Dec 2026)
- Admins edit the delivery fee for each customer category, normal and rainy (System Settings), in
  whole rupees with normal ≤ rainy ≤ Rs. 100. The starting rates are today's: student 20/30,
  lecturer 50/60, non-academic 10/30. No flat surcharge is added on top. Every rate change and every
  rain switch is recorded with the admin, the old and the new value and the time (Delivery fee
  history; `GET /api/admin/pricing-changes`), and the log names the admin.
- Each new delivery order saves its fee's parts: category, weather, normal fee, rain surcharge and
  the final fee (`delivery_fee`). They are never recalculated; orders placed earlier keep only their
  total. Checkout sends the fee it showed and is refused (409) if an admin changed it meanwhile.
  The receipt and tracking screen show "Rs. 30 (Rs. 20 + Rs. 10 rain)".
- Riders can report a delivery they can't complete (no answer, address, refused, other). Admins
  and the customer are told; nothing is charged. On the new Admin → Delivery Problems page an
  admin tells the rider to retry, or cancels the order with the usual fault rules, which closes
  the report.
- Migration 017: `delivery_fee_rates`, `pricing_changes`, the order fee parts, `delivery_problems`;
  rider fees in cancellation settlements may now be up to Rs. 100.

### Fixed
- Counter payments: staff must enter exactly the food total. Before, any larger amount was
  accepted and then ignored, so the record could disagree with what staff typed.
- README and technical documents: cash rules, cancellation and refund rules, ledger entries,
  payment gateway default, migrations 010 to 017 and the new routes.

### Added (cancellation rules and cash delivery, 11 Dec 2026)
- Cancelling before the kitchen accepts refunds everything paid. After it accepts, when the customer
  cancels, the cafeteria keeps 50% of the food (Rs. 120 → 60/60); the rider fee is never part of it.
  Cafeteria-caused cancels refund in full. A rider who already accepted the job is paid their fee:
  from the customer's wallet guarantee, or by the cafeteria when it caused the cancel.
- Cash delivery: the rider never carries food money. The customer pays the whole food bill at the
  cafeteria counter; staff record the receipt number and amount (their own orders only, once per
  receipt) at least an hour before the delivery slot, or the order is cancelled. The kitchen can't
  accept it until then, and the rider collects only the delivery fee. The old 11:00 cash cutoff no
  longer applies to delivery. Migration 016 adds the counter details to `payments`.
- Refund records (`refunds`) name their source (online, wallet, cash paid at the cafeteria) and
  status. Card refunds stay pending until staff mark them sent on the new Admin → Refunds page; a
  counter-paid refund stays pending until the cafeteria records handing the cash back.
- The rider-fee wallet guarantee now applies only to cafeteria-prepaid (cash) delivery; online- and
  wallet-paid deliveries need none (owner's decision D4). Cafeteria-prepaid delivery stays off while
  wallet top-ups are unavailable (decision D1). Category rainy rates are unchanged (D2).
- Admins cancelling an order must say who was at fault (customer, cafeteria or system).
- Customers see what a cancel would do before confirming; riders see the food amount and that it
  is paid.

### Fixed (refund, wallet and settlement audit, 11 Dec 2026)
- A stall donation racing a delivery order could spend the rider fee the wallet
  was holding. The donation now locks the wallet before it reads the hold.
- Rider actions (accept, pickup, complete) and the abandoned-job sweep lock the
  order before the job, the same order a cancel uses, so they can no longer
  deadlock with a cafeteria or admin cancel.
- A rider whose accepted job is cancelled now gets a notification.
- Only customers can top up a wallet.
- Delivery cash orders say "Pay on delivery" instead of "Pay on pickup".

### Changed
- **Rider fee is the rider's cash; J Eats takes and pays nothing** (owner's
  decisions, 11 Dec 2026, migration 015). New delivery orders (money_model v2)
  carry a rider fee by customer category and an admin weather switch: student
  Rs. 20/30, academic Rs. 50/60, non-academic Rs. 10/30 (normal/rainy). The
  customer pays it to the rider in cash; it is not in the order total and J Eats
  no longer pays riders the flat Rs. 150. One fee per cafeteria.
- **Wallet guarantee.** A delivery order needs the fee free in the wallet; it
  stays set aside (no money moves) until 24 hours after delivery. The wallet
  shows `riderFeeHeld` and `available`.
- **Unpaid-fee reports.** Within 24 hours a rider can report an unpaid fee; an
  admin approves (fee moves customer wallet -> rider wallet, one balanced
  journal) or rejects (nothing moves). New admin page Unpaid Rider Fees.
- **Promo codes come from cafeterias.** Cafeterias create percent or fixed codes
  for their own food on a new Promos page and pay for the discount. J Eats'
  codes (FIRSTBITE, CAMPUSCREW) stop working; their rows are kept. Admins can no
  longer create codes, only switch them off.
- Orders placed before this change keep the old rules (money_model v1).
- **Cafeteria opening hours: 6:00 AM to 8:00 PM, 8 PM strict.** Every
  cafeteria opens at 6:00 AM and closes at 8:00 PM by default (migration 014
  adds `vendors.opens_at`). Cafeteria admins can change both times on their
  dashboard, but a closing time after 8:00 PM is refused, and any older stored
  time later than that is treated as 8:00 PM (existing rows are not rewritten).
  Orders and reschedules must use a slot inside the cafeteria's hours; the
  8:00 PM slot is gone. Before opening time a cafeteria shows "Opens at ...".
- **Checkout says why cash is off.** After the daily cash cutoff the checkout
  now shows the reason under the payment buttons (not only on hover), the
  button reads "closed after 11:00", and the error no longer suggests card
  when online payments are unavailable.
- **Zero commission.** J Eats charges cafeterias no commission: new orders are
  fixed at 0% while `platform_settings.commission_enabled` is FALSE (the
  default). Cafeterias' configured rates and orders already placed are left
  exactly as they were. The admin finance summary's `platformRevenue` is now
  commission only, with `platformNet` for what is left after riders and
  discounts.
- **Online payments are off by default** (`PAYMENT_GATEWAY=unavailable`):
  card orders and online top-ups are refused with a clear message, and
  customers pay by wallet or cash. Simulated payments are allowed only in the
  test suite and are kept out of finance totals.
- Money amounts from requests are Decimal with at most 2 decimal places.
- **30-minute order lead.** An order (or a reschedule) must be at least 30
  minutes before its time slot; slots closer than that are not offered. The
  11:00 cash cutoff stays until COD deposits are built.
- Cash orders no longer write an empty checkout journal, and a cancelled
  order that was never paid reads "not charged".

### Added
- Migration 013 (finance foundations): `orders.money_model`,
  `platform_settings.commission_enabled`, `journal_entries` and
  `financial_transactions.journal_id`. It changes no money.
- Migration money guard: from 013 on, a migration that writes to a money
  table is refused before it runs, and one that changes any balance or ledger
  total is rolled back.
- Journals: a checkout, delivery, rider pay and refund each post one balanced
  journal with a unique idempotency key, so they can't be posted twice.
- `backend/finance_inspect.py`: a read-only money report to run before and
  after any money change.
- Admin **document viewer**: on Pending Approvals, View (or a click on a
  thumbnail) opens an applicant's uploaded document in a centred panel over
  the page, with the page blurred behind it, instead of a new tab. Images
  and PDFs are shown in place; it closes with ×, Esc or a click outside.
- Admin **Pending Approvals page** (`/admin/approvals`) with buttons for
  role, customer type and faculty (with counts), search, an "Email not
  verified" label, a Resend verification email action, and "Approve all
  shown" with a confirmation dialog. Bulk approval only approves pending
  applicants whose email is confirmed and is recorded in the activity log.
- Faculty for Customer → Student registration: a required list of the 11
  faculties of the University of Sri Jayewardenepura, stored in
  `users.faculty` (migration 011). Staff, riders and cafeterias are not
  asked. Students who registered earlier show as "Faculty not set".
- The Users page has the same role, customer type, faculty and status
  buttons. Overview cards link to their pages, with a Pending approvals card.
- `npm test` (frontend unit and integration tests) and `npm run test:e2e`
  (browser end-to-end check of registration and approvals).
- Joe, the AI assistant (Google Gemini): a chat panel in every signed-in
  workspace that answers questions about food available now,
  recommendations by budget and diet, the user's own orders, payments and
  wallet, rider jobs, the cafeteria's kitchen, and how J-Eats works, in
  English and Tamil (Sinhala in beta). Read-only tools run as the signed-in
  user; every price, status and balance shown is read from MariaDB. Privacy
  notice, personal-detail redaction, 30-day retention with delete one or all,
  per-user and platform limits, admin usage card and kill switch, a
  help knowledge base and a real-model evaluation script. See
  `docs/joe-assistant.md`. Migration 010.
- Project documentation in `docs/`: architecture diagram, technical
  document, test report, project report and presentation slides.
- This change log.

### Changed
- Customer → Student registration accepts only the **university student ID
  card** as proof. The "university record book" option is gone from the
  form, and the API refuses an upload labelled as a record book and files
  every student upload as "University Student ID Card". Earlier
  applications keep their stored label and file and can still be viewed.
- Applicants who haven't confirmed their email are now shown to admins
  (labelled "Email not verified") instead of hidden; they still cannot be
  approved until they confirm. Overview pending counts use the same list as
  the Pending Approvals page, so the two always agree.
- Review links and notifications open `/admin/approvals` instead of a
  section at the bottom of Overview (old `/admin#pending-approvals` links
  redirect).
- Python 3.11 or newer is now required (for the `google-genai` SDK).
- Shared read helpers moved out of route files into `catalog.py`,
  `order_views.py`, `wallet_views.py` and `courier_views.py`, so Joe and
  the routes use the same code; a test enforces the import layering.
- README rewritten to describe the full system (frontend, Flask API,
  MariaDB), setup, demo accounts, testing and project status.

### Fixed
- Closing times are enforced. After a cafeteria's `closes_at` (campus time)
  it shows "Closed for today" and takes no orders for today; pre-orders for
  a later day still work. The cafeteria's own open/closed switch is
  unchanged and still blocks everything.
- Pre-orders wait for their slot. The kitchen can accept one at once but can
  only start preparing it from 1 hour before its slot (admins can
  override). The kitchen page shows when it can start, and the customer's
  tracking page no longer says "about 20 min" for a pre-order.

## [0.9.0] Finished frontend · 2026-11-29 (PR #18)

### Added
- Admin Finance page: summary by period, ledger check, rider payout
  approval, cafeteria balances, commission rates, recorded payments, promo
  codes.
- Cafeteria Earnings page and dietary label picker on the menu.
- System Settings: on-time delivery target and background job timings.

### Changed
- In live mode the login pages hide demo shortcuts unless
  `NEXT_PUBLIC_SHOW_DEMO_LOGINS=true`.
- `schema.sql` and `seed.sql` start with `SET NAMES utf8mb4`.
- Next.js and eslint-config-next 16.4.6.

## [0.8.0] Phase 6: analytics · 2026-11-29 (PR #17)

### Added
- Admin, cafeteria and rider analytics computed in SQL; rider performance
  and leaderboard; acceptance rate from the new `job_offers` table.
- Date filters, paging (`X-Total-Count`, `X-Next-Offset`) and CSV export on
  admin lists and reports.
- Stock waste tracking and sell-through.
- Migration 009 (job offers, on-time target, dashboard indexes).

## [0.7.0] Phase 5: notifications · 2026-11-29 (PR #16)

### Added
- Notification types and categories, per-category in-app and email
  preferences.
- Event emails: account decisions, receipts, refunds, payouts, cafeteria
  payments.
- Live notification bell over Server-Sent Events with stream tickets.
- Migration 008.

## [0.6.0] Phase 4: customer features · 2026-11-29 (PR #15)

### Added
- Dietary labels on meals, customer dietary preferences and checkout
  warnings.
- Saved delivery addresses.
- Service ratings for delivery and cafeteria cleanliness; one review per
  meal per order.
- Admin management of fundraising stalls.
- Migration 007.

## [0.5.0] Phase 3: money · 2026-11-29 (PR #14)

### Added
- Money ledger (`financial_transactions`) for every wallet, cafeteria,
  platform and stall balance, with reconciliation.
- Cafeteria commission, earnings and settlements; rider payout requests
  approved by admins.
- Promo codes stored in the database.
- PayHere card payments behind `PAYMENT_GATEWAY=payhere` (simulated stays
  the default).
- Migration 006.

## [0.4.0] Phase 2: orders · 2026-11-29 (PR #13)

### Added
- One order state machine (`order_flow.py`) with actor history and admin
  override.
- Handover codes for deliveries, daily pickup tokens.
- Inventory movement log, sold-out hiding, low-stock alerts, daily opening
  stock.
- Live kitchen queue and wait estimate.
- Background jobs: auto-cancel, job release, pre-order reminders.
- Migration 005.

## [0.3.0] Phase 1: account security · 2026-11-29 (PR #12)

### Added
- Email confirmation on registration, password reset, change password.
- Sign out on every device via `token_version`.
- Rate limits on sign-in, registration and email requests.
- Email outbox with a background sender and retries.
- Migration 004.

## [0.2.1] Phase 0: foundation · 2026-11-29 (PR #11)

### Added
- Migration runner (`backend/migrate.py`) with checksums and status.
- GitHub Actions CI running pytest against MariaDB 10.11.
- Contract tests between the frontend service layer and the API.
- Campus map pins from the database (migration 003).

## [0.2.0] Every feature on MariaDB · 2026-11-24 to 2026-11-25 (PRs #8, #9, #10)

### Added
- Flask JWT sign-in, registration with documents and admin approvals.
- Admin users (suspend, reactivate), menu, vendors, reviews, favourites,
  slots, cafeteria dashboard, wallet, top-ups, stalls, orders, kitchen
  flow, rider jobs, notifications and admin dashboards backed by MariaDB.
- `NEXT_PUBLIC_LIVE_FEATURES` to switch features from mock to live one at a
  time.

## [0.1.2] Backend start · 2026-11-19 to 2026-11-23 (PRs #6, #7)

### Added
- MySQL/MariaDB schema (20 tables) and demo seed data.
- Flask backend skeleton: configuration, database connection, CORS, health
  checks.

## [0.1.1] Working frontend demo · 2026-11-16 (PRs #1 to #5)

### Added
- Role-based sign-in and theme-aware logos.
- Fully interactive frontend demo for all four roles on a browser
  (localStorage) mock database.
- Food photo upload on the cafeteria menu; fixed workspace sidebar.

## [0.1.0] Initial application · 2026-11-03

### Added
- Next.js application scaffold for J Eats.

---

## Changes from the proposal

| Proposal | What was built | Reason |
| --- | --- | --- |
| Stripe sandbox for card payments | PayHere (optional), simulated payments by default | PayHere works in LKR with Sri Lankan cards; Stripe does not onboard Sri Lankan merchants directly |
| React frontend | React through Next.js 16 | routing, layouts and route protection out of the box |
| MySQL | MariaDB 10.11 (MySQL-compatible, the database in XAMPP) | same SQL, used through phpMyAdmin as planned |
| Three roles (student, courier, cafeteria admin) | Four roles: customer, rider, cafeteria, platform admin | a separate platform admin approves accounts and manages money |
| Customers are students | Customers can be students, academic staff or non-academic staff | the proposal's motivation mentions staff and lecturers |
| Interactive map with live tracking | Schematic campus map of pins from the database; no GPS | not built yet (future work) |
| Courier matching by location and availability | Matching by availability (online, approved, one job at a time) | location matching not built yet |
| Gemini AI assistant | Joe, a read-only assistant (Gemini) for food, orders, wallet, payments and help, in English and Tamil (Sinhala beta) | write actions left for later, so the model can never change orders or money |
| Web and mobile application | Responsive web application | no installable mobile app yet |
| Deployment in December | Not deployed | scheduled after documentation |
| Added beyond the proposal | Money ledger with reconciliation, commission and settlements, rider payout approval, promo codes, dietary labels, handover codes, background jobs, email outbox, live notifications, CSV exports, migrations and CI | needed to run a real service safely |
