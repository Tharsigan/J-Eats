# J-Eats live tracking: acceptance tests

Companion to the other six documents. Each test has an ID, the requirement it proves, the phase that must make it pass, how it is run, and the pass condition. Backend tests go in `backend/tests/` (pytest against MariaDB, as CI does today [CONFIRMED `.github/workflows/backend-tests.yml`]); frontend tests use the frontend test runner added in Phase 0 (N7) and Playwright for end-to-end; field tests are run on campus with real phones.

Kinds: **U** unit · **I** integration (API + DB) · **E** end-to-end (browser) · **L** load · **F** field (on campus) · **M** manual check.

**Release gate:** every test listed for a phase must pass before that phase ships to production. All existing backend tests (36 files today, including `test_finance.py`, `test_wallet.py`, `test_order_flow.py`, `test_courier.py`, `test_rider_cash_fee.py`, `test_counter_payment.py`) must pass **unchanged** in every phase, except where a test documents the job-open timing and is deliberately updated in Phase 3 (listed in AT-DISP-1).

---

## 1. Money and lifecycle preservation (INV-1 to INV-4)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-MONEY-1 | Full existing suite runs unchanged | I | every | 100% pass; no edits to finance, wallet, settlement or handover tests |
| AT-MONEY-2 | Schema guard: migrations 021–024 don't alter money tables | U | 2–6 | A test parses new migrations and fails if they mention `payments`, `ledger_entries`, `wallets`, `wallet_transactions`, `refunds`, `cancellation_settlements`, `rider_fee_claims`, `payout_requests` |
| AT-MONEY-3 | **GPS has no effect on money or delivery**: complete the same order (a) with no tracking session, (b) with tracking showing the rider 2 km away/off campus, (c) with tracking showing the rider at the drop-off, (d) with tracking paused | I | 4 | Identical order status history, ledger entries, wallet balances, rider fee and settlement rows in all four cases (compared row-by-row excluding ids/timestamps) |
| AT-MONEY-4 | Early dispatch + **cafeteria-fault cancel** during `preparing` after a rider accepted | I | 3 | Settlement charges the cafeteria the rider fee exactly as `settlement.py` defines; customer refund unchanged from today's cafeteria-fault rule |
| AT-MONEY-5 | Early dispatch + **system cancel** (no-rider timeout path, D-2) and **customer cancel** in each state where cancel is allowed | I | 3 | Refunds and fees follow existing rules; no fee for a rider who never accepted; ledger balanced |
| AT-MONEY-6 | COD/cash fee: rider tracking view shows `cashFeeToCollect` equal to existing cash-fee data | I | 4 | Values identical to `test_rider_cash_fee.py` expectations |
| AT-MONEY-7 | Handover code: wrong code 5 times still locks as today; correct code completes regardless of GPS state | I | 4 | Existing behaviour unchanged; session ends `delivered` only after the code succeeds |
| AT-MONEY-8 | `TRANSITIONS` unchanged | U | every | Snapshot test of `order_flow.TRANSITIONS` equals today's value |

## 2. Delivery journey (requirement B)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-JRN-1 | Happy path through all 9 steps (final spec §6.1): job opens at `preparing`, accept, Start, at_pickup, pickup (only once `ready`), to_dropoff, at_dropoff, handover code, session ended | I + E | 3–5 | Each step produces the expected order status, job status, tracking stage and SSE events for customer, rider and cafeteria |
| AT-JRN-2 | Pickup attempted while `preparing` | I | 3 | Refused exactly as today |
| AT-JRN-3 | Cancel at every step | I | 3–4 | Session ends `cancelled` in the same transaction; viewers get `tracking.ended`; chat read-only; settlement as today |
| AT-JRN-4 | Order reaches `ready` without a job (setting `job_open_status=ready`, or job creation failed) | I | 3 | Fallback opens exactly one job; `uq_jobs_order` never violated |
| AT-JRN-5 | Concurrent accept by two riders | I | 3 | Exactly one succeeds (existing lock), the other gets 409 |

## 3. Dispatch and reassignment (requirement 9, B12)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-DISP-1 | Job opens at `preparing` by default; setting switches back to `ready` | I | 3 | Updated tests in `test_order_flow.py`/`test_courier.py` document the new timing |
| AT-DISP-2 | No rider within `no_rider_alert_minutes` | I | 3 | Cafeteria + admin notified once; customer offered switch-to-pickup and cancel-with-refund; both actions work |
| AT-DISP-3 | Pickup deadline counts from `max(accepted_at, ready_at)` | I | 3 | A rider who accepted early isn't released while food is still preparing; released 15 min after `ready` if not picked; a rider at `at_pickup` isn't released |
| AT-DISP-4 | Rider release before pickup | I | 3 | Job `open`, `job_offers.response='released'`, rider in `job_declines`, session `job_lost`, no money movement |
| AT-DISP-5 | Release after pickup | I | 3 | Refused |
| AT-DISP-6 | **Reassignment access cut-off**: rider A released, rider B accepts | I | 4–6 | A gets 404 on tracking, contact, chat, my-location; A's open stream ends that order; B starts `assignment_no=2`; B sees only assignment-2 chat plus system lines; customer's shared location cleared |
| AT-DISP-7 | Open job board payload | I | 3 | Contains place name, route distance, food-ready estimate; contains **no** coordinates, note, customer name or phone (N3) |
| AT-DISP-8 | Real job distance | I | 3 | `distance_m` equals router output ±1 m; no random value (N5) |

## 4. GPS tracking (requirement A, 3, 11, 14)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-GPS-1 | Start only by the assigned rider on an accepted/picked job; consent version stored | I | 4 | Others get 404; stale consent → 409 `stale_consent` |
| AT-GPS-2 | Idempotent start | I | 4 | Two concurrent starts → one session (unique generated column) |
| AT-GPS-3 | **Clock skew**: device clock +10 min, −10 min, drifting | I | 4 | Fixes accepted; freshness by server time; `clock_skew` flag set; state `live` while fixes arrive |
| AT-GPS-4 | **Bad fix and re-anchoring**: one 2 km jump; bad anchor followed by 3 consistent real fixes | U + I | 4 | Single jump never moves the public marker; after a bad anchor the marker recovers within 3 fixes (B10) |
| AT-GPS-5 | Low accuracy (> 100 m) | U | 4 | Keeps session alive; marker doesn't move; no geofence trigger |
| AT-GPS-6 | **Off-campus clipping** | I | 4 | Rider fix outside polygon: customer and cafeteria payloads and SSE events contain no coordinates, state `approaching_campus`; no `tracking_points` row stored; rider's own view still works |
| AT-GPS-7 | Freshness states | U + I | 4 | `live` ≤ 30 s, `delayed` 30–120 s, `lost` > 120 s with "last seen near ⟨place⟩"; `paused` shows no marker |
| AT-GPS-8 | Out-of-order and duplicate fixes | U | 4 | Ignored without error |
| AT-GPS-9 | Offline queue | E | 4 | Network off 60 s then on: queued fixes sent in order, batches ≤ 10, older than 2 min dropped except latest |
| AT-GPS-10 | Permission denied / GPS off / timeout | E | 4 | Correct screens; delivery still completable with handover code |
| AT-GPS-11 | Tracking ends on delivered, cancelled, job lost, rider stop, admin | I + E | 4 | Session ended with right reason; rider page clears watch and wake lock; `last_*` NULL |
| AT-GPS-12 | Geofence arrival needs 2 good fixes ≥ 5 s apart; manual buttons within 150 m or weak GPS | U + I | 4 | Correct; `manual_arrival` flag recorded; **order status untouched** |
| AT-GPS-13 | Location post never locks orders | I | 4 | Location posts complete while a test holds the order row lock |
| AT-GPS-14 | Send interval and heartbeat | U | 4 | 5 s moving, 15 s idle, at least one per 15 s |

## 5. Routing, ETA and campus data (requirement C, 5)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-ROUTE-1 | Campus GeoJSON validation | U | 2 | Every canteen and drop-off point has surveyed coordinates and an entrance/handover node connected to the graph; no coordinates derived from `places.ts` pixels |
| AT-ROUTE-2 | Router correctness on a fixture graph | U | 2 | Shortest path; mode filters (steps excluded for bicycle/motorbike); closed gate avoided by time; restricted polygon avoided |
| AT-ROUTE-3 | Disconnected graph | U | 2 | Partial route + dotted approximate connector; never a single straight line |
| AT-ROUTE-4 | Re-route trigger | I | 4 | > 35 m off for 3 good fixes → new route version; at most once per 20 s |
| AT-ROUTE-5 | ETA | U | 4 | Formula per final spec §7.5; never "0 min" before arrival; clamps observed speed |
| AT-ROUTE-6 | Field route check | F | 2 | Walk/ride 10 representative routes; router distance within ±15% of measured; no route through a locked gate or forbidden area |
| AT-ROUTE-7 | Router performance | U | 2 | p95 < 20 ms per query on the full campus graph |

## 6. Drop-off and location sharing (requirement D, 2, 6)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-LOC-1 | Choose official point at checkout | I + E | 3 | Order stores `drop_location_id`, coordinates, note; old clients sending only `destination` still work |
| AT-LOC-2 | Pin snapping | I | 3 | Within 60 m of a handover node → snapped; outside campus → 422 `outside_campus`; restricted → 422 `restricted_area`; no node → 422 `no_access_point` |
| AT-LOC-3 | Change drop-off before pickup only | I | 3 | Allowed before pickup; refused after; rider route recomputed |
| AT-LOC-4 | Customer share 5/15/30 min | I + E | 5 | Rider receives `tracking.customer_location`; cafeteria and other riders never do; stops at expiry, stop, delivery, cancel, reassignment; position cleared |
| AT-LOC-5 | Customer share rate limit | I | 5 | > 1 per 10 s → 429 |
| AT-LOC-6 | Admin manages drop-off points | I | 2–3 | Add/move/deactivate audited; old orders still show their point |

## 7. Phone and calling (requirement E, 1, 8)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-PHN-1 | Rider registration requires phone | I | 3 | Missing/invalid → 422; valid inputs normalized to E.164 (`0771234567`, `+94 77 123 4567`, `94771234567` → `+94771234567`) |
| AT-PHN-2 | Riders can't clear phone; others validated | I | 3 | As specified |
| AT-PHN-3 | Existing rider without phone can't accept | I | 3 | 409 `phone_required` with clear message |
| AT-PHN-4 | Rider contact endpoint | I | 6 | Customer of the order during accepted/picked → phone + `tel:`; logged; other users and after delivery → 404 |
| AT-PHN-5 | Phone never in other payloads | I | 3–6 | Grep of all JSON responses and SSE events in the journey test finds the rider phone only in the contact endpoint response |
| AT-PHN-6 | Call button | E + F | 6 | `tel:` opens the dialler on Android Chrome and iOS Safari |

## 8. Chat (requirement F, 7)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-CHAT-1 | Send/receive in real time | I + E | 6 | Message appears on the other side ≤ 2 s on staging |
| AT-CHAT-2 | De-duplication by `clientId` | I | 6 | Retried send creates one message |
| AT-CHAT-3 | **Reconnect recovery** | E | 6 | Kill the stream, send 5 messages from the other side, reconnect: all 5 appear once, in order (stream replay + REST catch-up) |
| AT-CHAT-4 | Tab hidden 10 minutes then visible | E | 6 | Missed messages appear without reload |
| AT-CHAT-5 | Read status | I + E | 6 | "Seen" appears after the other side views; pointer never moves backwards |
| AT-CHAT-6 | Sensitive guard | U + I | 6 | Refuses the order's handover code (any spacing), Luhn-valid 13–19 digit numbers, `eyJ…` JWT shapes, "password: …", "OTP …"; allows normal numbers (room 214, phone-free text) |
| AT-CHAT-7 | XSS payloads rendered as text | E | 6 | `<img onerror>` etc. shown literally; no script execution |
| AT-CHAT-8 | Window | I | 6 | Opens on accept; read-only 30 min after end → 409 `conversation_closed` |
| AT-CHAT-9 | Rate limits | I | 6 | 11th message in a minute → 429; 151st in a day → 429 |
| AT-CHAT-10 | Notification throttling | I | 6 | "New message from your rider" without body, ≤ 1 per 2 min, not when viewing |
| AT-CHAT-11 | Report | I | 6 | Creates a delivery problem with transcript; admin access audited |

## 9. Cafeteria interface (requirement G)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-CAF-1 | Riders arriving strip | I + E | 5 | One request for the board; states update via stream |
| AT-CAF-2 | Compact map shows riders only before pickup, only on campus | I + E | 5 | After pickup the rider disappears from the cafeteria map |
| AT-CAF-3 | **No destination data** | I | 5 | Cafeteria responses and SSE events contain no drop-off coordinates, note, customer position or post-pickup route (schema-level assertion on every cafeteria payload); destination as place name only |
| AT-CAF-4 | Arrival notification | I | 5 | "⟨Rider⟩ is at the counter for ⟨order⟩" once per arrival |

## 10. Authorization and security

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-AUTH-1 | **Authorization matrix** over every new endpoint × 9 actor types × 5 order states (security doc §4) | I | 3–6 | Expected code for every cell; `None` → 404 |
| AT-SEC-1 | Stream ticket | I | 5 | Expired, wrong `aud`, reused `jti` (same process), tampered `oids` → refused |
| AT-SEC-2 | Stream re-validation | I | 5 | Suspending the user or bumping token version ends the stream within one wake; losing order access ends that order's events |
| AT-SEC-3 | Role filtering of SSE events | I | 5 | Cafeteria never receives `tracking.route` after pickup, `tracking.customer_location`, or chat events |
| AT-SEC-4 | Cross-worker JWT | I (staging) | 0 | 200 sequential authenticated requests against 2 gunicorn workers all succeed; app refuses to start in production without a strong `JWT_SECRET` (B2) |
| AT-SEC-5 | ProxyFix | I (staging) | 0 | Client IP recorded correctly behind the host; a forged `X-Forwarded-For` from outside doesn't change the rate-limit key (B7) |
| AT-SEC-6 | Headers | M + E | 0 | CSP (report-only then enforced), HSTS, nosniff, Referrer-Policy, Permissions-Policy present; MapLibre works under CSP |
| AT-SEC-7 | Cookie flags | E | 0 | `jeats-token` has `Secure; SameSite=Lax` in production |
| AT-SEC-8 | Logs | M | 5 | Access logs show `/api/live` without query string; no coordinates at INFO; phone masked |
| AT-SEC-9 | HttpOnly migration | I + E | 7 | Token not readable from JS; CSRF without header refused; bad `Origin` refused; dual mode works for one release; existing auth tests pass |
| AT-SEC-10 | Mock exclusion | U (CI) | 0, 4 | Production build contains no `tracking-playground` or `lib/tracking/mocks`; app refuses to start with `NEXT_PUBLIC_USE_MOCKS=true` in production |
| AT-SEC-11 | Repo hygiene | M | 0 | No `*.sql` dumps in the repo folder; `.gitignore` pattern covers them, not `database/migrations/` |

## 11. Live stream and reconnection (B3, B11)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-LIVE-1 | One stream per tab | E | 5 | Notification bell and tracking page share one EventSource |
| AT-LIVE-2 | Notifications unchanged | I + E | 5 | `notifications` event name and shape identical to today; old endpoints work as aliases |
| AT-LIVE-3 | Cursor reconnect | I | 5 | Reconnect with `since`: missed chat replayed, tracking snapshot if behind, no duplicates |
| AT-LIVE-4 | Stream lifetime and keep-alive | I | 5 | `bye` at 300 s, keep-alive every 15 s, client reconnects ≤ 5 s |
| AT-LIVE-5 | No DB connection held while idle | I | 0/5 | 50 idle streams → open DB connections stay ≤ worker threads actively querying (measured via `SHOW PROCESSLIST`) |
| AT-LIVE-6 | Network flap on mobile | E | 5 | Airplane mode 20 s: UI shows offline banner, then recovers state without reload |

## 12. Background workers and retention (B1)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-BG-1 | Three processes in staging | M | 0 | gunicorn, `background.py`, `mailer.py` running; `/api/health/live` shows last pass < 2 min |
| AT-BG-2 | Duplicate-safe | I | 0 | Two background processes: GET_LOCK keeps one active; mailer claim sends each email once |
| AT-BG-3 | Existing jobs run under deployment | I (staging) | 0 | Unaccepted orders auto-cancel and abandoned jobs reopen as today |
| AT-RET-1 | Points retention | I | 4 | Points older than 7 days after session end deleted in batches |
| AT-RET-2 | Chat retention | I | 6 | Bodies older than 30 days after end NULL with `purged_at`; read pointers kept |
| AT-RET-3 | Live fields cleared | I | 4 | `last_*`, `anchor_*`, `cust_*` NULL at session end |

## 13. Load (assumed peak; replace with real numbers)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-LOAD-1 | 300 concurrent streams + 40 active riders posting every 5 s + 40 sharing customers, 30 minutes, on the chosen host with `-w 2 --threads 150` | L | 5 | p95 location post < 300 ms; p95 event delivery < 2 s; no 5xx; DB connections < 60% of `max_connections`; memory stable; no worker timeout kills |
| AT-LOAD-2 | Normal API latency under that load | L | 5 | Menu, orders and checkout p95 within 20% of baseline |
| AT-LOAD-3 | Stream cap | L | 5 | Above per-process cap new streams get 503 + `Retry-After`; existing streams unaffected |
| AT-LOAD-4 | Hosting long-response behaviour | L | 0 | A 300 s SSE response survives the host's proxy (no premature cut, no buffering) |

## 14. Mobile browsers and devices (requirement 15)

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-MOB-1 | Rider flow on Chrome Android (2 versions), Samsung Internet, Safari iOS 16.4+ | E + F | 4 | Permission prompt after explanation, watch works, wake lock (where supported) keeps screen on, background → resume banner and fresh fix |
| AT-MOB-2 | Customer tracking on the same browsers + desktop Chrome/Edge/Firefox/Safari | E | 5 | All states render; sheet snap points; safe areas respected |
| AT-MOB-3 | Low-end Android (≤ 2 GB RAM, 4 cores) | F | 5 | First map paint ≤ 3 s on 4G; pan ≥ 30 fps; low-end mode disables pitch/glow/pulse |
| AT-MOB-4 | WebGL unavailable | E | 5 | List-only fallback with ETA, stage, call, chat |
| AT-MOB-5 | Battery | F | 4 | 30-minute rider session on a mid-range Android: report drain; target ≤ 10% with screen on (informational) |
| AT-MOB-6 | Indoor GPS at each canteen | F | 1/4 | Record accuracy at all 10 counters; tune geofence radius per canteen |

## 15. UI and accessibility

| ID | Test | Kind | Phase | Pass condition |
|---|---|---|---|---|
| AT-UI-1 | Every customer state (UI spec §8.1 table) in dark and light | E (visual) | 4–5 | Screenshots match approved designs; copy as specified |
| AT-UI-2 | No marker for `lost`, `paused`, `approaching_campus`, `ended` | E | 4 | Asserted from map source data |
| AT-UI-3 | Markers not hidden behind sheet | E | 4 | At each snap point, rider and target are inside the padded viewport |
| AT-UI-4 | Honest animation | U + E | 4 | No movement without a new fix; no extrapolation; cut on > 150 m jumps; reduced motion disables animation |
| AT-UI-5 | Accessibility | E | 5 | Lighthouse a11y ≥ 95; keyboard-only flow; `aria-live` announces stage changes and ETA ≤ once/min; contrast checks pass |
| AT-UI-6 | Illustrated map unchanged (INV-5) | U (CI) | every | `CampusWorldMap.tsx`, `PlacePanel.tsx`, `places.ts` and `/customer/map` have no diff from the pre-project baseline except separately approved changes; visual snapshot unchanged |

## 16. Deployment smoke (each release)

1. `/api/health` and `/api/health/live` OK; background and mailer last pass < 2 min.
2. Log in as customer, rider and cafeteria on two workers; token works across requests (AT-SEC-4).
3. Open the live stream; receive `hello` and a notification.
4. Run a staging order end to end with a real phone on campus (or staging trace with a **real** device walking a test path); handover code completes the order.
5. Turn `TRACKING_ENABLED` off during a delivery: delivery completes normally (INV-1).
6. Check headers and cookie flags.
7. Confirm `NEXT_PUBLIC_USE_MOCKS` is false and the playground route returns 404.

## 17. Field test plan (Phase 1, Phase 4 and before launch)

- Survey: all canteens, entrances, drop-off points, gates, stairs, hostel boundaries (with photos and timestamps).
- Two riders (bicycle, walking) × 10 routes × 2 times of day; record GPS traces, accuracy and time.
- Validate geofences at each canteen and drop-off point; tune radii.
- Mobile data coverage along routes; note dead zones.
- Customer side: 5 testers sharing location from hostels and faculties.
- Results recorded in `field-survey/` with a summary table that feeds radii, speeds and the graph.
