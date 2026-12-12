# J-Eats live GPS tracking: final specification

| | |
|---|---|
| Version | 1.0 (final for implementation), 12 Dec 2026 |
| Repository baseline | `main` at **`a4e8013`** (PR #47 merged 12 Dec 2026, 5:36 PM). No backend, database or auth change since `98910fd`, so every backend finding in the verification report still holds. Re-checked today. |
| Status | Specification only. No application code, migration or package has been changed. |
| Companion documents | `LIVE_TRACKING_IMPLEMENTATION_ROADMAP.md`, `LIVE_TRACKING_DATABASE_DESIGN.md`, `LIVE_TRACKING_API_DESIGN.md`, `LIVE_TRACKING_UI_UX_SPEC.md`, `LIVE_TRACKING_SECURITY_AND_PRIVACY.md`, `LIVE_TRACKING_ACCEPTANCE_TESTS.md` |
| Supersedes | `live-gps-tracking-plan.md` (rev 2), `critical-review.md`, `verification-and-final-architecture.md`. Where they differ, this document wins. |

**Where these files live.** In `docs/live-tracking/` (committed with Phase 0). A copy also sits in the project's shared folder.

**Labels.** **[CONFIRMED]** = verified in the current code. **[PROPOSED]** = new functionality defined by this spec. **[FIELD]** = needs measurement on campus. **[UNVERIFIED]** = can't be checked yet (usually because the host isn't chosen). **[DECISION]** = needs your answer (listed in section 12).

---

## 1. Goals and non-goals

**Goals:** real GPS tracking of the assigned rider through the whole delivery journey; a geographically accurate, premium campus tracking map for customers, riders and cafeterias; real campus routing with ETA and distance; customer-selected drop-off points and customer-to-rider location sharing; mandatory rider phone with Call Rider; in-app customer–rider chat; strict privacy; zero change to money, handover and order-state rules.

**Non-goals for this release:** background GPS after the browser is closed (a later native wrapper); public links that show a rider's live position to people outside J-Eats (postponed unless you approve them separately); Redis, WebSockets or microservices; number masking; SMS verification of phones.

---

## 2. Invariants (must hold in every phase)

| ID | Invariant | How it's enforced |
|---|---|---|
| INV-1 | **GPS never decides payment, delivery, refunds or settlement.** | `order_flow.change_status`, `courier._check_handover`, `settlement.settle` and `finance.*` never read tracking tables. Acceptance test AT-MONEY-3 completes a delivery with tracking off and with tracking showing the rider 2 km away; ledger, wallet and status results must be identical. |
| INV-2 | **The handover code is the only proof of delivery.** | `POST /courier/jobs/<id>/complete` stays unchanged [CONFIRMED `routes/courier.py:181-235`]. |
| INV-3 | **No new order statuses; `TRANSITIONS` unchanged.** | Tracking has its own stage field. The one change to order flow is *when* a delivery job opens (section 6.2), using existing statuses. |
| INV-4 | **Money tables untouched.** | No migration alters `payments`, `ledger_entries`, `wallets`, `wallet_transactions`, `refunds`, `cancellation_settlements`, `rider_fee_claims`, `payout_requests`. Existing finance and settlement tests must pass unchanged. |
| INV-5 | **The illustrated map stays as it is.** | `/customer/map`, `CampusWorldMap.tsx`, `PlacePanel.tsx`, `places.ts` and the home preview are not modified for tracking. The tracking map is a separate component tree. |
| INV-6 | **No simulated GPS in production.** | Location ingestion accepts only fixes posted by the assigned rider's authenticated device. The dev-only trace player (UI development) is excluded from production builds and can't call the ingestion endpoint (UI/UX spec §10.4). |
| INV-7 | **Off-campus rider coordinates are never shown to anyone but the rider.** | Server-side clipping (section 5.5). |
| INV-8 | **Existing migrations are never edited.** | New migrations start at 021; the runner's checksums enforce it [CONFIRMED `backend/migrate.py`]. |

---

## 3. Confirmed repository baseline

| Area | Current behaviour [CONFIRMED] | Relevance |
|---|---|---|
| Roles and auth | `customer`, `courier` (rider), `cafeteria`, `admin`. JWT bearer, `require_role` re-reads the user each request, refuses suspended, unapproved or revoked tokens (`auth.py:112-150`, `token_version`). | Reused for every new endpoint. |
| Frontend auth storage | JWT in localStorage (`lib/stores/auth.ts:29-45`) **and** in a JS-written cookie `jeats-token` with no `Secure` flag (`auth.ts:15-20`). | B8/N2: fixed in Phase 0; HttpOnly migration planned. |
| Order statuses | `placed → accepted → preparing → ready → out_for_delivery → delivered`, `cancelled` from several; roles per move in `order_flow.TRANSITIONS`. | Tracking follows these. |
| Delivery jobs | Created in `change_status` when a delivery order becomes `ready` (`order_flow.py:162`, `_open_job` at 213). One per order (`UNIQUE uq_jobs_order`). `distance_m` random (`order_flow.py:225`). | Changed: open at `preparing`; real distance. |
| Job assignment | `accept` locks rider, then order, then job; checks online switch and one active job (`courier.py:71-80`, `115+`). Abandon: reopened 15 min after `accepted_at` (`background.py:99-135`), `job_offers.response='released'`. No release endpoint; no timeout for open jobs. | Reassignment and dispatch rules (section 6). |
| Pickup and delivery | `/pickup` needs order `ready` → `out_for_delivery`; `/complete` needs the 4-digit handover code, 5 attempts then locked (`courier.py:181-235`). | Unchanged. |
| Payments | Wallet, card (PayHere, off by default), cash. Cash delivery: food paid at the cafeteria counter beforehand; the rider collects only the delivery fee in cash at the door (`rider_fee.py`, `settlement.py:15-23`). | Rider screen keeps showing "collect only your fee". Untouched. |
| Cancels and settlement | `settlement.settle` by fault (customer/cafeteria/system); a "committed" rider (accepted or picked) is compensated (`settlement.py:20-23`, `143+`). | Early dispatch makes committed-rider cancels more common (N6): tests required. |
| Notifications and SSE | `/api/notifications/stream` with 60 s tickets; holds one DB connection for up to 300 s (`routes/notifications.py:294-334`, connection at 307); one stream per tab via `WorkspaceShell` → `NotificationBell` (`NotificationBell.tsx:28-36`). Client re-tickets with a new `EventSource` (`lib/api/notifications.ts:177-201`). | Becomes the unified `/api/live`. |
| Background work | `background.py` (GET_LOCK, duplicate-safe) and `mailer.py` (atomic claim), started only under `python app.py` (`app.py:92-102`), **not** under gunicorn. | B1: fixed in Phase 0. |
| Rate limits | DB buckets in `security.py`; IP from `request.remote_addr`, no ProxyFix (`security.py:36-39`). | B7: fixed in Phase 0. |
| Campus data | Illustrated map places: pixels on a 2000 × 1414 image (`places.ts`). `campus_locations`: 0–100 grid, old demo names, none of the current 10 canteens (migration 003). `saved_addresses.campus_location_id` exists. **No latitude/longitude anywhere.** | New geographic data (section 7). |
| Rider registration | No phone collected; `users.phone VARCHAR(20)` set only via `PATCH /auth/me`, unvalidated; vehicle mode in `verification_applications.extra`. | Mandatory E.164 phone. |
| Design system | Inter (text), Plus Jakarta Sans (display), Noto Sans Tamil; light `--bg #f6f3ec`, `--brand #17873a`; dark `--bg #0a1326`, `--surface #111e37`, `--brand #45c46c` (`app/globals.css`). Components: `Badge`, `Button`, `Card`, `Chip`, `SegmentedControl`, `StatCard`, `PageIntro`, `ThemeProvider`. | Visual identity for the tracking UI. |
| Mock mode | `NEXT_PUBLIC_USE_MOCKS` defaults to the browser mock database (`lib/api/client.ts:4-40`). | Tracking is live-API only. |
| CI | Backend pytest only (`.github/workflows/backend-tests.yml`). | Frontend CI added in Phase 0 (N7). |
| Deployment config | None in the repository. | Defined in Phase 0 (N8). |

---

## 4. Actors and what each can see

| Actor | During an active delivery they can see |
|---|---|
| Customer (order owner) | Their rider's live position (only on campus), route, ETA, distance, stage, rider name, vehicle, **phone number**, chat; their own drop-off point; the handover code |
| Assigned rider | Own position; pickup canteen; customer's authorized drop-off point and note; customer's shared live position (if shared); route; chat; customer phone only if [DECISION D-4] allows |
| Cafeteria (order's vendor) | Assigned rider's name, vehicle, approach status, ETA and position **before pickup only**; pickup status; order items. **Not** the drop-off coordinates, the customer's note or the route beyond the canteen |
| Other riders | Open job board: canteen, drop-off **place name**, item count, fee. **No** coordinates, customer name, note or phone |
| Admin | Operational views with every read of positions, trails or chats audited |
| Anyone else | Nothing |

Full matrix: `LIVE_TRACKING_SECURITY_AND_PRIVACY.md` §2.

---

## 5. GPS tracking (requirement A)

### 5.1 Functional requirements

| ID | Requirement |
|---|---|
| FR-GPS-1 | Location comes only from the rider device's browser Geolocation API (`watchPosition`, `enableHighAccuracy: true`, `maximumAge: 0`, `timeout: 20 s`). No simulated or manually typed positions in production. |
| FR-GPS-2 | Tracking starts only when the rider taps **Start delivery journey** on an accepted job. The permission prompt is triggered from that tap, after a screen that explains why location is needed, who sees it, and when it stops. Consent time and notice version are stored. |
| FR-GPS-3 | Foreground tracking only. The UI tells the rider to keep the page open; Screen Wake Lock is requested where supported and re-acquired on return to the page. |
| FR-GPS-4 | The rider sees GPS accuracy (±m), sharing state (live / weak GPS / offline with queued count / paused) and connection state. The customer sees `live`, `delayed`, `lost`, `paused`, `approaching campus` or `not started`, with "updated N s ago". |
| FR-GPS-5 | Permission denied: a blocked screen with per-browser steps to re-enable; the delivery can still be completed with the handover code. Position unavailable (GPS off): "GPS is off or no signal", keep watching. Timeout: "Waiting for GPS…". |
| FR-GPS-6 | Network interruption: fixes queue on the device (max 60, persisted in `sessionStorage`), retried with backoff (1, 2, 4, 8, 15 s cap) in batches of up to 10, in order. Fixes older than 2 minutes are dropped except the latest. |
| FR-GPS-7 | **Freshness is judged by server receive time**, never by the device clock (section 5.3). |
| FR-GPS-8 | Impossible jumps are flagged and kept out of the public marker, but **can never freeze it permanently** (re-anchoring, section 5.3). |
| FR-GPS-9 | Tracking ends when the delivery is delivered or cancelled, when the job is lost or reassigned, when the rider stops sharing, or by admin action. The rider page clears the watch and releases the wake lock; viewers receive a final event. |
| FR-GPS-10 | Send interval: 5 s while moving, 15 s while still (speed < 0.5 m/s for 30 s), configurable in `platform_settings`. High accuracy may be relaxed while waiting at the counter for more than 2 minutes. |

### 5.2 Client-side filtering

Drop a fix before sending if it moved less than max(5 m, accuracy/2) **and** less than 15 s have passed since the last sent fix. Always send at least one fix every 15 s while active (a heartbeat that keeps the state `live`). Fixes with accuracy above 100 m are still sent (they update "last seen") but are flagged by the server.

### 5.3 Server-side validation algorithm [PROPOSED]

For each fix in a batch, in device-time order:

1. **Shape:** finite numbers; lat ∈ [−90, 90], lng ∈ [−180, 180]; accuracy 0–5,000 m; reject (0, 0). A malformed batch gets 400.
2. **Clock offset:** per session, `offset = median(received_at − device_ts)` over the first 3 fixes, refreshed every 20 fixes. `corrected_ts = device_ts + offset`. If |offset| > 60 s, set flag `clock_skew`. **Never reject for skew.**
3. **Freshness (server time):** a fix whose `corrected_ts` is more than 120 s before `received_at` is stored as `late` (kept in history if useful, never moves the marker). Ordering: drop a fix whose `corrected_ts` ≤ the last accepted fix's (duplicate or out of order).
4. **Campus clipping:** if the fix is outside the campus polygon, record only `outside_campus` (no coordinates in history; `last_*` set to NULL for viewers); the stage stays as is and viewers see "approaching campus".
5. **Accuracy:** accuracy > 100 m → `low_accuracy`: updates `last_received_at` (keeps the session alive) but doesn't move the public marker or count for geofences or speed.
6. **Plausibility with re-anchoring:** keep an **anchor** = last fix with accuracy ≤ 30 m. Compute `d = max(0, distance(fix, anchor) − fix.accuracy − anchor.accuracy)` and `v = d / Δt`. If `v` ≤ 15 m/s (campus maximum, configurable) → accept and make it the new anchor if its accuracy ≤ 30 m. If `v` > 15 m/s → flag `speed_jump` and hold it as a **candidate**. If the next 3 consecutive candidates are consistent with **each other** (pairwise `v` ≤ 15 m/s), re-anchor on the latest candidate and accept it. The marker therefore recovers within 3 fixes after a bad anchor. Five re-anchors in one session raise an admin flag (possible spoofing).
7. **Write:** a conditional update without locking the order (section 6.5); sampled history only when moved ≥ 10 m or 15 s passed.
8. **Derived values:** geofence evaluation (5.4), route progress, remaining distance and ETA (7.5), `seq` bump, hub notification.

### 5.4 Geofences (informational only)

`at_pickup` when 2 fixes ≥ 5 s apart, each with accuracy ≤ 30 m, are within the canteen entrance's radius (default 40 m, per canteen, set from the survey [FIELD]). `at_dropoff` likewise for the drop-off point. Manual buttons "I'm at the counter" and "I've arrived" are available within 150 m or when GPS is weak; they set flag `manual_arrival`. **Geofences never change order status, money or completion.**

### 5.5 Privacy states for viewers

| State | Shown to customer/cafeteria | Condition |
|---|---|---|
| `not_started` | "Kasun accepted · live location starts when they set off" | Job accepted, no session |
| `approaching_campus` | ETA only, no coordinate | Latest accepted fix outside the campus polygon |
| `live` | Position | Last good fix ≤ 30 s ago (server time) |
| `delayed` | Last position, greyed, "updated 45 s ago" | 30–120 s |
| `lost` | No marker; "last seen near ⟨nearest place name⟩ N min ago" | > 120 s |
| `paused` | No marker; "Rider paused location sharing" | Rider paused |
| `ended` | No marker | Session ended |

---

## 6. Delivery journey and lifecycle integration (requirement B)

### 6.1 Journey, mapped to existing states

| # | Journey step | Order status [CONFIRMED values] | Job status | Tracking stage [PROPOSED] | Who acts |
|---|---|---|---|---|---|
| 1 | Rider receives a delivery (accepts an offered job) | `preparing` (early dispatch) or `ready` | `open → accepted` | — | Rider (existing accept + phone check) |
| 2 | Rider navigates to the canteen | same | `accepted` | `to_pickup` (after Start) | Rider taps Start |
| 3 | Rider reaches the canteen | same | `accepted` | `at_pickup` (geofence or manual) | Automatic / rider |
| 4 | Rider confirms pickup (existing workflow) | `ready → out_for_delivery` | `accepted → picked` | `to_dropoff` | Rider (existing `/pickup`, still blocked until `ready`) |
| 5 | Rider navigates to the customer | `out_for_delivery` | `picked` | `to_dropoff` | Rider |
| 6 | Customer watches the rider | `out_for_delivery` | `picked` | `to_dropoff` | Customer |
| 7 | Rider reaches the destination | `out_for_delivery` | `picked` | `at_dropoff` | Automatic / rider |
| 8 | Handover code confirms delivery (existing) | `→ delivered` | `→ delivered` | `ended` (`delivered`) | Rider enters the customer's code |
| 9 | Tracking session ends | `delivered` | `delivered` | `ended` | System (hook in `change_status`) |

Cancellation at any step: `change_status(..., "cancelled")` ends the session (`cancelled`) in the same transaction, the conversation becomes read-only, viewers get `tracking.ended`. Settlement runs exactly as today.

### 6.2 Early dispatch (your decision, 12 Dec 2026)

- A delivery job opens when the order moves to **`preparing`** (today: `ready`). The existing open-at-`ready` stays as a fallback for an order that reached `ready` without a job. `uq_jobs_order` plus the order row lock keep it to one job per order [CONFIRMED safe].
- Admin setting `job_open_status` (`preparing` default, `ready` to switch back).
- Rider job list shows "Food ready in about N min" from the existing kitchen queue estimate.
- `/pickup` still requires `ready` (unchanged).

### 6.3 Dispatch and abandonment rules (fix for B12) [PROPOSED]

| Rule | Behaviour | Setting (default) |
|---|---|---|
| No rider found | Job still `open` N minutes after opening → notify cafeteria and admins; tell the customer "Still finding a rider" and offer **switch to pickup** or **cancel with a full refund** (system fault, via the existing settlement path) | `no_rider_alert_minutes` (10) |
| Pickup deadline | Rider accepted but hasn't picked up within N minutes **after the order became `ready`** → job reopens (existing abandon code path, timer base changed from `accepted_at` to `max(accepted_at, ready_at)`); a rider whose session is `at_pickup` is not released | `job_abandon_minutes` (15, existing) |
| Rider release | Rider may release an accepted job **before pickup**: `POST /courier/jobs/<id>/release`. Job → `open`, `job_offers.response='released'` (enum exists [CONFIRMED migration 009]), rider added to `job_declines`, session ended `job_lost`. No money moves. | — |
| Rider suspended mid-delivery | Suspension of a rider with an active job notifies admins, who reassign or cancel through existing admin tools | — |

`ready_at` comes from `order_status_history` (the `ready` row). No new order status.

**Business consequence to accept (N6):** more cancels will happen with a committed rider. A **cafeteria-fault** cancel during `preparing` after a rider has accepted means the cafeteria pays the rider fee, as `settlement.py` already defines. The docstring line "system cancels happen before any rider exists" must be updated, and tests added (AT-MONEY-4/5).

### 6.4 Reassignment

When a job reopens (pickup deadline, release or admin action), in the same transaction: end the old session (`job_lost`); clear the customer's shared position; the old rider immediately loses tracking, chat and contact access (404); the customer is told "Finding a new rider" (existing notification). The next rider starts a new session with `assignment_no + 1`, sees only chat from their own assignment (plus system lines), and gets a fresh route.

### 6.5 Concurrency rules

- Location writes **never** lock `orders`. Read the job without a lock; then `UPDATE tracking_sessions … WHERE id=? AND status='active' AND courier_id=? AND (last_fix_at IS NULL OR last_fix_at < ?)`. Zero rows → 409 `session_not_active` or ignored as stale.
- Stage changes tied to order status run **inside** `change_status` under the existing order lock.
- Route computation runs **after commit** (`tx.after_commit`), in its own short transaction, bumping `route_version` and `seq`.
- At most one active session per order, enforced by a unique generated column (database design §3).

---

## 7. Campus geography and routing (requirement C)

### 7.1 Data sources

| Dataset | Source | Not allowed |
|---|---|---|
| Basemap (roads, buildings, land use, water) | OpenStreetMap, as a campus-area PMTiles extract | — |
| Path network for routing | OpenStreetMap ways plus paths added after a field survey (contributed back to OSM so licensing stays clean), exported as `campus_paths.geojson` | **Pixel coordinates from the illustrated map** (`places.ts`) must not be used as geometry |
| Places (canteens, drop-off points, landmarks) | Names from `places.ts` / the original map; **coordinates from a GPS field survey** [FIELD], OSM where verified | Invented coordinates |
| Entrances | Surveyed customer-facing entrance per canteen; handover point per drop-off location [FIELD] | Building centroids as route ends |
| Access rules | Gates (opening hours), restricted areas, hostel handover points, vehicle restrictions, stairs [FIELD] [DECISION D-6] | — |

Attribution "© OpenStreetMap contributors" is always visible on the map.

### 7.2 Graph model

Nodes: path intersections, entrances, drop-off handover points, gates. Edges: `length_m`, `kind` (road, footway, steps, service, crossing), `modes` (walk, bicycle, motorbike), `oneway`, `gate_id`, `restricted` flag. Gates have opening hours; edges through a closed gate are removed at query time. Restricted-area polygons remove edges inside them. Hostel premises are modelled as a restricted polygon with a **handover node** on its boundary when riders may not enter [DECISION D-6].

### 7.3 Algorithm

A* with a haversine heuristic over the in-memory graph (a few hundred to a few thousand edges; milliseconds per query), filtered by the rider's vehicle mode and the current time. Start and end snap to the nearest permitted edge (with the connector segment drawn). If no connected path exists (data gap), return the best partial path plus a **dotted "approximate" connector**; never a single straight canteen-to-customer line.

### 7.4 When routes are computed

Job opens (canteen → drop-off; stored as `courier_jobs.route_distance_m`, replacing the random distance); session start (rider → canteen); pickup (canteen → drop-off); re-route when the rider is > 35 m from the route for 3 consecutive good fixes (at most once per 20 s).

### 7.5 ETA and remaining distance

`remaining_m` = route length after the rider's projection onto the route. `speed` = mode default (walk 1.3, bicycle 4.0, motorbike 6.0 m/s; configurable [FIELD]) blended with the observed speed (EWMA of good fixes over 60 s, clamped to 0.5–1.5 × default). Before pickup: `ETA = max(kitchen remaining time, time to canteen) + 1 min counter + canteen→drop-off time + 1 min handover`. After pickup: `remaining_m / speed + 1 min`. Shown rounded up in minutes; never "0 min" before arrival.

---

## 8. Customer location selection and sharing (requirement D)

| ID | Requirement |
|---|---|
| FR-LOC-1 | At checkout the customer chooses a **drop-off location** from the official list (canteen-agnostic campus points, e.g. "Soratha Girls Hostel – Drop-off point 2"), or a saved address that links one. |
| FR-LOC-2 | The customer can **place or adjust a pin** on the tracking-style map. The pin must be inside the campus polygon and outside restricted areas; the server snaps it to the nearest reachable handover node within 60 m and shows the snapped point ("Your rider will meet you here"). Pins that can't be snapped are refused with a clear message. |
| FR-LOC-3 | The order stores `drop_location_id` and/or the snapped pin coordinates, plus the free-text note ("Room 214, ring twice") and the existing `destination` text the rider reads. |
| FR-LOC-4 | The rider receives the authorized drop-off point (coordinates, name, note) **only after accepting**. Open job boards show the place name only (N3). |
| FR-LOC-5 | **Share my location with my rider:** during `to_dropoff` / `at_dropoff` (and optionally `to_pickup`), the customer can share their live position for 5, 15 or 30 minutes. Their browser posts their position every 15 s (or when moved > 10 m); it is clipped to campus and shown **only to the current rider**. It stops at expiry, on "Stop sharing", at delivery, cancel or reassignment. |
| FR-LOC-6 | The customer sees the rider's actual position when permitted (5.5), the route, ETA and remaining distance. |
| FR-LOC-7 | Drop-off points are managed by admins (add, move, deactivate, set radius and handover node), audited. Deactivated points stay referenced by old orders. |

---

## 9. Rider phone and calling (requirement E)

| ID | Requirement |
|---|---|
| FR-PHN-1 | **Phone is mandatory at rider registration** (`POST /auth/register` with role `courier`). |
| FR-PHN-2 | Validation and normalization to **E.164** (`+94771234567`). Accepted inputs include `0771234567`, `+94 77 123 4567`, `94771234567`. [DECISION D-5]: Sri Lankan mobiles only, or any country via the `phonenumbers` library. |
| FR-PHN-3 | `PATCH /auth/me` validates and normalizes for every role; riders can't clear their phone. |
| FR-PHN-4 | Existing riders without a valid phone can't accept jobs until they add one (clear message; one-off read-only report lists them). |
| FR-PHN-5 | The customer sees the **assigned rider's phone number** and a **Call Rider** button (`tel:+94…`) only while the job is `accepted` or `picked` for their own order. The number is fetched from a dedicated endpoint (never embedded in list or job-board payloads) and every fetch is logged. |
| FR-PHN-6 | Phone numbers never appear on open job boards, share pages, cafeteria views (unless [DECISION D-8]) or notifications. After delivery or cancel, the endpoint returns 404. |
| FR-PHN-7 | Rider-to-customer calling: only if the customer has a phone and opts in per order [DECISION D-4]; otherwise chat only. |

---

## 10. Chat (requirement F)

| ID | Requirement |
|---|---|
| FR-CHAT-1 | Customer ↔ assigned rider messages, order-scoped, real time via `/api/live`, history kept for the retention period. |
| FR-CHAT-2 | Sending: REST `POST` with a client-generated `clientId` (UUID); the server de-duplicates on (sender, clientId). |
| FR-CHAT-3 | Every message has a server id (monotonic per database) used as the SSE event id. |
| FR-CHAT-4 | **Reconnection recovery:** the live stream accepts the last seen message id per order and replays newer ones; the client also calls `GET …/messages?after=` on reconnect and on returning to the page, and de-duplicates by id. |
| FR-CHAT-5 | Read status: a read pointer per (order, user); "Seen" under the last read message; unread counts per order. |
| FR-CHAT-6 | **Assignment-aware access:** each message records the rider of its assignment. A rider reads only messages from their own assignment plus system lines. After reassignment the old rider gets 404. |
| FR-CHAT-7 | The conversation opens when a rider accepts and becomes read-only 30 minutes after delivery or cancel. |
| FR-CHAT-8 | **Sensitive-content guard:** the server refuses a message that contains the order's handover code, a 13–19 digit number passing the Luhn check (card number), a JWT-shaped string (`eyJ…`), or the words "password"/"OTP" followed by a value. The client warns before sending. Messages are plain text only (no HTML, no auto-linking). |
| FR-CHAT-9 | Rate limits: 10 messages/minute and 150/day per user per order. Body 1–500 characters. |
| FR-CHAT-10 | Notifications say "New message from your rider" (no body), at most one per conversation per 2 minutes, only when the recipient isn't viewing the chat. |
| FR-CHAT-11 | Quick replies ("I'm at the gate", "On my way", "Coming down now", "At the counter") and system lines for key events. |
| FR-CHAT-12 | "Report conversation" opens a delivery problem with the transcript attached (with consent wording). Admin reading of chats only through that report, audited [DECISION D-3]. |

---

## 11. Cafeteria interface (requirement G)

| ID | Requirement |
|---|---|
| FR-CAF-1 | "Riders arriving" panel on the cafeteria orders board: assigned rider name/initials, vehicle, order number, items count, approach state (not started / on the way · ETA · distance / at the counter / picked up at time), pickup status chip. One request for the whole board. |
| FR-CAF-2 | Compact canteen-centred map (radius ~600 m) showing approaching riders' positions **only before pickup** and only on campus. |
| FR-CAF-3 | Never shows drop-off coordinates, the customer's note, the customer's shared position, or any route beyond the canteen. The destination appears as a **place name only** (N3/S4: today's free-text destination display is reduced to the place name). |
| FR-CAF-4 | Rider arrival (`at_pickup`) creates a cafeteria notification "Kasun is at the counter for JE-2841". |

---

## 12. Unresolved decisions

| ID | Decision | Recommendation |
|---|---|---|
| D-1 | Is live tracking mandatory for riders, or optional with the customer told "live location unavailable"? | Optional per delivery, recorded; riders with a high no-tracking rate reviewed. Mandatory tracking pushes people to fake it. |
| D-2 | No-rider timeout value and customer options | 10 min alert; options: switch to pickup, or cancel with full refund (system fault). |
| D-3 | Admin access to chats | Only via a reported delivery problem, audited. |
| D-4 | Can the rider call the customer? | Only if the customer adds a phone and opts in for that order. |
| D-5 | Phone scope | Sri Lankan mobile numbers only (`^\+947[0-8]\d{7}$`) unless foreign students need others; then `phonenumbers`. |
| D-6 | Hostel entry and gate rules for riders | Confirm with the university; until then, handover points outside hostels and only gates known to be open. |
| D-7 | Official drop-off point list and naming ("Drop-off point 2") | You provide the list; the survey fixes coordinates. |
| D-8 | Should cafeterias see the rider's phone? | No by default; they call through J-Eats support. |
| D-9 | Hosting provider for the API | Any always-on host with gthread support; must be chosen before ProxyFix is configured. |
| D-10 | Retention periods (points 7 days, chat 30 days, backups ≤ 14 days) | Accept as defaults. |
| D-11 | Map labels: English only, or also Sinhala/Tamil | English first; fonts already support Tamil. |
| D-12 | Third-party "follow my order" links | Postponed; if approved later, status/ETA only, no rider coordinates. |
| D-13 | "Applied Canteen", "Rathnasara Building", "Sumedhi Statue", "Juice bar" (seen in the references) | Confirm whether they exist; the references' labels look AI-generated. |

## 13. Field verification required

Real coordinates and entrances of the 10 canteens; all drop-off points and their handover nodes; gates and opening hours; stairs and paths unsuitable for bicycles or motorbikes; OSM coverage of campus paths and buildings; GPS accuracy indoors at each canteen; real distances between neighbouring canteens (on the original map Kale Kade/Grind Cafe are ~80 px apart and Suziko/Hela Bojuna ~75 px; real metres unknown); typical walking and cycling speeds on campus; mobile data and Wi-Fi coverage along routes.

## 14. Cannot be verified yet

Hosting behaviour (long-lived responses, idle timeouts, HTTP/2, range requests for PMTiles) until D-9 is chosen; actual peak load (the spec sizes for an assumed 300 tabs / 40 deliveries; replace with real numbers); OSM data quality for campus; legal requirements under Sri Lanka's Personal Data Protection Act No. 9 of 2022 (which provisions are in force; confirm with the university).

## 15. Findings resolution

| Finding | Resolution in this spec | Phase |
|---|---|---|
| B1 workers not started under gunicorn | Three-process deployment; health shows last pass | 0 |
| B2 debug default and per-worker secret | `DEBUG` defaults false; production refuses to start without a valid secret; cross-worker token smoke test | 0 |
| B3 stream threads and DB connections | Unified `/api/live`, one per tab; short-lived DB connections; per-process hub | 0 (connections), 5 (unified stream, hub) |
| B4 off-campus position | Server clipping; `approaching_campus` state | 4 |
| B5 third-party rider links | Postponed (D-12) | — |
| B6 share tokens in URL | Not applicable while postponed; if built: fragment URLs, hashed, ≤ 60 min | — |
| B7 ProxyFix | Configured for the chosen host's exact hop count; forged-header test | 0 |
| B8 token storage, headers | `Secure` cookies, CSP and headers now; HttpOnly migration plan (security doc §7) | 0 / 7 |
| B9 clock dependence | Server-time freshness, per-session offset | 4 |
| B10 frozen marker | Anchor + candidate re-anchoring | 4 |
| B11 chat loss on reconnect | Event ids, per-order cursors, REST catch-up | 5–6 |
| B12 dispatch gaps | No-rider alert, pickup deadline from `ready`, release endpoint | 3 |
| N1 local DB dumps | Move out of the repo folder; `.gitignore` pattern | 0 (do today) |
| N2 JS cookie without Secure | `Secure`; HttpOnly migration | 0 / 7 |
| N3 open-job data to all riders | Place name only on the board; coordinates and note after accept | 3 |
| N4 canteens missing from `campus_locations` | Migration 021 seeds surveyed canteens | 2 |
| N5 random job distance | Real route distance | 3 |
| N6 settlement assumption | Accepted explicitly; docstring update; tests | 3 |
| N7 no frontend CI | Lint, type-check, tests, build job | 0 |
| N8 no deployment config | Process definitions, gunicorn config | 0 |
| N9 no background health | `/api/health/live` with last-pass age | 0 |
| N10 Inner Park missing | Area label in the tracking map's place data (illustrated map unchanged) | 1–2 |
| N11 lockfile churn | Align npm version; don't commit accidental rewrites | 0 |
| N12 role cookie routing | Informational; API enforces roles | — |
| N13 tickets in logs | Strip query strings from access logs; single-use tickets | 5 |

## 16. Requirement coverage matrix

| # | Your requirement | Where specified | Phase |
|---|---|---|---|
| 1 | Mandatory rider phone registration | §9 FR-PHN-1–4; API §5; DB 023 | 3 |
| 2 | Customer-to-rider location sharing | §8 FR-LOC-5; API §4; DB 022 | 5 |
| 3 | Actual rider GPS tracking | §5; API §3; DB 022 | 4 |
| 4 | Complete delivery journey | §6.1; UI spec; tests AT-JRN | 3–5 |
| 5 | Real campus geographical routing | §7; DB 021; API §2 | 1–2 |
| 6 | Customer-selected drop-off location | §8 FR-LOC-1–4, 7; DB 021–022 | 2–3 |
| 7 | Real-time customer–rider messaging | §10; API §6; DB 024 | 6 |
| 8 | Calling functionality | §9 FR-PHN-5–7; API §5 | 6 |
| 9 | Rider reassignment handling | §6.3–6.4; DB constraints | 3–4 |
| 10 | Accurate lifecycle integration | §2, §6 | 3–4 |
| 11 | Off-campus coordinate privacy | §5.5; security doc | 4 |
| 12 | Illustrated map preservation | INV-5 | all |
| 13 | Payment and settlement preservation | INV-1, INV-4; AT-MONEY | all |
| 14 | GPS interruption and recovery | §5.1 FR-GPS-5/6, §5.3, §5.5 | 4–5 |
| 15 | Mobile browser compatibility | UI spec §9; tests AT-MOB | 4–7 |
| A | Permission explanation, accuracy display, stop on end | FR-GPS-2, 4, 9 | 4 |
| C | MapLibre, OSM, PMTiles, GeoJSON, gates, entrances, hostels, restricted areas | §7 | 1–2 |
| F | No handover codes, passwords, tokens or payment data in chat | FR-CHAT-8 | 6 |
| G | Cafeteria: no destinations or full routes | FR-CAF-3 | 5 |
| UI | Premium design, colours, responsive, reduced motion, honest animation | UI/UX spec | 2, 4–6 |
| Sec | IDOR, SSE protection, rate limits, HTTPS, proxy, headers, HttpOnly plan, retention | Security doc | 0, 4–7 |

Nothing from the original requirements is omitted. Two items are deliberately narrowed, with reasons: background GPS after the browser closes is impossible in browsers (native wrapper later), and public third-party rider-tracking links are postponed for rider safety (D-12).

## 17. Critical implementation risks

1. **Campus data quality**: if OSM paths are sparse, Phase 1 grows and routes look wrong. Mitigation: survey early, contribute to OSM.
2. **Browser foreground limits**: riders switching apps cause gaps. Mitigation: honest states, wake lock, rider guidance; native wrapper later.
3. **Stream capacity on the chosen host**: unverified until D-9. Mitigation: the Phase 0 staging smoke test and the Phase 5 load test are gates.
4. **Settlement side effects of early dispatch** (N6). Mitigation: money regression tests before Phase 3 ships.
5. **Privacy mistakes in new endpoints** (IDOR, cafeteria leakage). Mitigation: one `order_access()` helper and the parameterized authorization matrix test.
6. **Scope creep in UI polish**. Mitigation: UI spec defines a finite component set and states.
7. **Indoor GPS at canteens** causing wrong arrival signals. Mitigation: informational-only geofences, manual buttons.

## 18. Recommended first phase

**Phase 0 (production safety)**, starting now, with **Phase 1 (campus survey and OSM audit)** in parallel because it involves no code. Remove the local database dumps from the repository folder today (N1).

## 19. Readiness statement

**The specification is ready for implementation, starting with Phase 0.** Phases 0 and 1 can start immediately. Phase 2 needs Phase 1's surveyed data. Phases 3–6 need the decisions in §12 marked for them (D-1, D-2, D-4, D-5, D-6, D-7 before Phase 3; D-3 before Phase 6). Phase 5 can't ship until the load test passes on the chosen host (D-9). No part of the specification requires changing payment, wallet, refund, settlement, handover or order-transition logic.
