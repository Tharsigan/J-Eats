# J-Eats live tracking: implementation roadmap

Companion to `LIVE_TRACKING_FINAL_SPEC.md`. Phases 0–7, each with objective, files, database changes, dependencies, tasks, risks, verification and acceptance. Test IDs refer to `LIVE_TRACKING_ACCEPTANCE_TESTS.md`; decisions D-n to final spec §12.

**Rules for every phase**
- One pull request (or a small series) per phase, behind server-side feature flags where user-visible.
- Existing tests pass unchanged (AT-MONEY-1); no money, handover or `TRANSITIONS` change (INV-1–4); the illustrated map is untouched (INV-5, AT-UI-6).
- Migrations are new files from 021 upward; existing migrations are never edited (INV-8).
- Production never uses mock data (INV-6). UI work with mock data runs in the parallel track below.

---

## Dependency graph

```
Phase 0a (code safety) ──┬──────────────────────────────► Phase 3 ──► Phase 4 ──► Phase 5 ──► Phase 6 ──► Phase 7
Phase 0b (host, D-9) ────┤                                  ▲            ▲           ▲ (load gate needs 0b)
Phase 1 (survey, no code)┴──► Phase 2 (geo data, router, map)┘            │           │
Parallel UI track (mocks) ─── starts after 0a CI; feeds 2, 4, 5, 6 ───────┴───────────┘
Decisions: D-11, D-13 → before 2 · D-1, D-2, D-4, D-5, D-6, D-7 → before 3 · D-10 → before 4 · D-8 → before 5 · D-3 → before 6 · D-9 → before 0b
```

Phase 3 needs Phase 2 because real job distance and drop-off snapping use the router and the surveyed points. Phase 5 needs Phase 0b because the load test must run on the real host. No phase depends on a later one.

---

## Phase 0: production safety and foundations

**Objective.** Make the current system safe to extend: background work actually runs, secrets and debug defaults are safe, rate limits see real IPs, streams don't hold DB connections, frontend has CI, deployment is defined. No tracking features yet.

Split: **0a** (code changes, no hosting needed) and **0b** (needs the host chosen, D-9).

**Files** [CONFIRMED existing unless marked new]
- `backend/config.py` (`DEBUG` default false), `backend/auth.py` (refuse to start without a valid secret outside tests)
- `backend/app.py` (ProxyFix wrap, security headers `after_request`, `/api/health/live`), `backend/security.py` (uses corrected `remote_addr`)
- `backend/routes/notifications.py` (stream: borrow/release DB connection per check instead of holding `get_db()` for 300 s)
- `backend/background.py`, `backend/mailer.py` (write a last-pass heartbeat to `worker_heartbeats`; run as their own processes), new `backend/heartbeat.py`, new `backend/wsgi.py` (production entry point)
- new: `backend/gunicorn.conf.py` (`workers=2`, `worker_class="gthread"`, `threads=150`, `timeout=120`), new `Procfile` or host config (web, background, mailer)
- `lib/stores/auth.ts` (`Secure; SameSite=Lax` on the cookie in production)
- `next.config.ts` (security headers; CSP report-only)
- new: `.github/workflows/frontend-ci.yml` (lint, type-check, tests, build, mock-exclusion check)
- `.gitignore` (SQL dump pattern, excluding `database/migrations/`)
- new: `docs/live-tracking/` (commit the seven documents)

**Database changes.** Migration `020_worker_heartbeats.sql` (one row per worker, updated after every pass). The tracking migrations therefore start at 021.

**Dependencies.** 0a: none. 0b: D-9 (host).

**Tasks**
1. **Today, outside code:** move `backend/j_eats_backup*.sql` dumps out of the local repository folder into a private location; treat them as personal data (N1).
2. Align the npm version used locally with CI to stop lockfile churn; don't commit the accidental rewrite (N11).
3. `DEBUG` default false; startup refuses missing/weak `JWT_SECRET` when not testing (B2).
4. Stream DB-connection change (B3, first part).
5. Three-process deployment definition and gunicorn config (B1, N8).
6. `/api/health/live` with background/mailer last pass, open streams (N9).
7. Cookie `Secure` flag; security headers; CSP in report-only (B8 part, N2).
8. Frontend CI including the mock-exclusion check and a production assertion that `NEXT_PUBLIC_USE_MOCKS` is false (N7, INV-6).
9. Server-side feature flags in settings: `TRACKING_ENABLED`, `CHAT_ENABLED`, `LIVE_STREAM_ENABLED` (default off).
10. **0b:** ProxyFix hop count for the host (B7); verify a 300 s SSE response passes the host's proxy; strip query strings from access logs (N13).

**Risks.** Changing `DEBUG` default breaks a local setup that relied on it (mitigation: document `FLASK_DEBUG=true` for development). Host proxy buffers SSE (mitigation: AT-LOAD-4 before Phase 5).

**Verification.** AT-MONEY-1, AT-MONEY-8, AT-SEC-4, AT-SEC-5, AT-SEC-6, AT-SEC-7, AT-SEC-10, AT-SEC-11, AT-BG-1, AT-BG-2, AT-BG-3, AT-LIVE-5, AT-LOAD-4.

**Acceptance.** All listed tests pass on staging; background jobs observably run under gunicorn; tokens work across workers; health endpoint green.

---

## Phase 1: campus survey and OSM audit (no code)

**Objective.** Produce accurate campus geography: places, entrances, drop-off handover points, gates, restricted areas, paths. This is the base for routing and the map.

**Files.** Data only, in a new `data/campus/` folder later committed: `places.geojson` (canteens, drop-off points, landmarks, Inner Park area, N10), `campus_paths.geojson`, `gates.geojson` (with hours), `restricted.geojson` (incl. hostel premises), `campus_boundary.geojson`, `field-survey/` (photos, traces, accuracy table).

**Database changes.** None.

**Dependencies.** None. Decisions D-6 (hostel rules), D-7 (official drop-off list), D-13 (which reference labels are real) needed to finish.

**Tasks**
1. Audit OSM coverage of campus roads, footpaths and buildings (it couldn't be checked from here; Overpass was blocked).
2. Field survey with a phone GPS: 10 canteen entrances, every drop-off point and handover node, gates and hours, stairs, bicycle/motorbike restrictions.
3. Measure indoor GPS accuracy at each counter (AT-MOB-6) and real distances between neighbouring canteens.
4. Add missing paths to OSM (keeps licensing clean) and export the GeoJSON.
5. Confirm names (D-13) and the drop-off list (D-7) with you.

**Risks.** Sparse OSM data makes the survey longer; access restrictions unknown (D-6).

**Verification.** AT-ROUTE-1 (data validation script, run in Phase 2), survey checklist complete, field photos for each point.

**Acceptance.** Every canteen and drop-off point has surveyed coordinates and an entrance/handover point; path network connects all of them; you've approved names and the drop-off list.

---

## Phase 2: campus geography, router and tracking map foundation

**Objective.** Load surveyed geography into the database, provide the campus router and geo API, and build the premium MapLibre tracking map (no live data yet).

**Files**
- new: `database/migrations/021_campus_geo.sql` (DB design §3.1)
- new: `backend/campus_geo.py` (load graph, A* router, snapping, gate hours, restricted filtering), new `backend/routes/campus.py` (`GET /api/campus/geo`, `POST /api/campus/dropoff/resolve`), registered in `backend/app.py`
- new: `scripts/build_campus_tiles.sh` (PMTiles extract) and a static hosting location for `campus.pmtiles`, styles, glyphs, sprites
- new frontend: `components/tracking/TrackingMap.tsx`, `trackingStyle.ts`, `PlaceMarkers.ts`, `RouteLayer.ts`, `useTrackingCamera.ts`; `lib/tracking/` helpers
- admin: drop-off point management in the existing admin area (add/move/deactivate, audited)
- `package.json`: add `maplibre-gl`, `pmtiles` (the first new dependencies; versions pinned at implementation time)

**Database changes.** Migration 021: campus location geometry columns, entrances, `place_key`, `is_dropoff`, `geofence_m`, `geo_source`; seeds surveyed canteens (N4) and drop-off points.

**Dependencies.** Phase 0a (CI), Phase 1 data, D-11 (labels).

**Tasks**
1. Migration 021 and seed loader that refuses coordinates not from the survey files.
2. Router with mode filters and approximate connectors; unit tests on a fixture graph.
3. Geo API with caching headers.
4. PMTiles build and self-hosting; OpenFreeMap allowed only in development.
5. Dark and light styles from the UI tokens; markers; route layer; camera with sheet-aware padding.
6. Admin drop-off management.

**Risks.** Tile hosting must support HTTP range requests (verify on the chosen static host). MapLibre bundle size (load only on tracking pages).

**Verification.** AT-ROUTE-1, AT-ROUTE-2, AT-ROUTE-3, AT-ROUTE-6 (field), AT-ROUTE-7, AT-LOC-6, AT-MONEY-2, AT-UI-6.

**Acceptance.** The tracking map renders the real campus in both themes with correct canteen and drop-off positions; routes between any canteen and drop-off point look right on campus and pass the field check.

---

## Phase 3: dispatch, drop-off selection and rider phone

**Objective.** Early dispatch at `preparing` with safe abandonment rules, structured drop-off at checkout, real job distance, mandatory rider phone, and narrowed open-job data.

**Files**
- new: `database/migrations/022_delivery_tracking.sql` (orders drop-off columns, `courier_jobs.route_distance_m`, tracking tables created now, used from Phase 4), `023_rider_contact.sql` (DB design §3.2–3.3)
- `backend/order_flow.py` (open job at `preparing` per setting, keep `ready` fallback; tracking-stage hook stub), `backend/background.py` (no-rider alert; pickup deadline from `max(accepted_at, ready_at)`)
- `backend/routes/courier.py` (phone check on accept, `POST /courier/jobs/<id>/release`, open-job payload narrowed, real distance), `backend/routes/orders.py` (`dropLocationId`/`dropPin`/`dropNote` on create, change drop-off before pickup, rider view narrowed for open jobs, cafeteria destination as place name)
- `backend/routes/auth.py` (phone required for riders, E.164 normalization), new `backend/phone.py`
- `backend/settlement.py` (docstring only, N6), new tests for early-dispatch cancels
- new: `backend/order_access.py`
- frontend: checkout drop-off picker (`components/tracking/DropoffPicker.tsx`), rider registration phone field, job board changes, no-rider banner with switch-to-pickup/cancel

**Database changes.** 022 and 023 as designed. No change to money tables.

**Dependencies.** Phase 2 (router, points). Decisions D-1, D-2, D-4, D-5, D-6, D-7.

**Tasks**
1. Migrations 022, 023.
2. Early dispatch with setting and fallback; update the tests that document job-open timing (AT-DISP-1).
3. No-rider alert and customer options using existing cancel and pickup paths.
4. Pickup deadline base change; release endpoint.
5. Drop-off at checkout with snapping; change before pickup.
6. Real job distance from the router (N5).
7. Rider phone mandatory; existing riders without a phone blocked from accepting with a clear message; report of affected riders.
8. Narrow open-job and cafeteria payloads (N3, FR-CAF-3).
9. `order_access()` helper and the authorization matrix test skeleton.
10. Settlement docstring update and money tests for early-dispatch cancels.

**Risks.** Early dispatch changes cancel economics (N6): the main business risk; covered by AT-MONEY-4/5. Riders without phones can't work until they add one (communicate ahead).

**Verification.** AT-MONEY-1, AT-MONEY-4, AT-MONEY-5, AT-JRN-2, AT-JRN-3, AT-JRN-4, AT-JRN-5, AT-DISP-1 to AT-DISP-5, AT-DISP-7, AT-DISP-8, AT-LOC-1 to AT-LOC-3, AT-PHN-1 to AT-PHN-3, AT-PHN-5, AT-AUTH-1 (endpoints so far).

**Acceptance.** Jobs open while preparing; no order is stuck without an alert; riders can't hold a job indefinitely; checkout stores a valid drop-off; every active rider has a valid E.164 phone; all money tests pass.

---

## Phase 4: rider GPS tracking

**Objective.** Real GPS from the assigned rider's browser, validated and clipped server-side, with the rider navigation screen and a customer tracking page.

**Files**
- new: `backend/tracking.py` (validation algorithm, clock offset, anchor/candidate re-anchoring, clipping, geofences, ETA, route progress), new `backend/routes/tracking.py` (rider: GET, start, PATCH state, locations, arrived; customer: GET snapshot)
- `backend/order_flow.py` (stage updates and session end inside `change_status`), `backend/routes/courier.py` (end session on reopen/release), `backend/background.py` (points retention, live-field clearing)
- frontend: `lib/tracking/geolocation.ts`, `freshness.ts`, `components/tracking/RiderPreStart.tsx`, `StageActionBar.tsx`, `GpsStatusPill.tsx`, `RiderMarker.tsx`, `useAnimatedPosition.ts`, pages `/courier/jobs/[id]/navigate` and `/customer/orders/[id]/track`

**Database changes.** None new (tables from 022); settings rows for intervals and consent version.

**Dependencies.** Phase 3. D-10 (retention).

**Tasks**
1. Session lifecycle with consent and idempotent start.
2. Location ingestion with rate limits, no order lock, conditional updates.
3. Validation algorithm, clipping, low-accuracy handling, re-anchoring.
4. Geofences and manual arrival (informational only).
5. Routes after commit; re-route rule; ETA.
6. Rider navigation UI with wake lock, offline queue, permission states.
7. Customer tracking page reading the snapshot endpoint every 5 s **behind `TRACKING_ENABLED` for a staff/beta group only** (the stream replaces polling in Phase 5).
8. Retention jobs for points and live fields.

**Risks.** Browser background limits (honest states, guidance). Indoor GPS at canteens (manual buttons). Polling load limited by the beta flag.

**Verification.** AT-MONEY-3, AT-MONEY-6, AT-MONEY-7, AT-JRN-1 (to step 9 via polling), AT-GPS-1 to AT-GPS-14, AT-ROUTE-4, AT-ROUTE-5, AT-DISP-6 (tracking part), AT-RET-1, AT-RET-3, AT-MOB-1, AT-MOB-5, AT-MOB-6, AT-UI-1 to AT-UI-4.

**Acceptance.** On campus, a real rider's journey is visible to a beta customer with correct states; off-campus positions are never shown; completing with the handover code is unaffected by any GPS condition.

---

## Phase 5: unified live stream, location sharing and cafeteria view

**Objective.** Replace polling and the notification-only stream with one `/api/live` stream per tab; add customer-to-rider location sharing and the cafeteria "Riders arriving" view; pass the load gate.

**Files**
- new: `backend/routes/live.py` (ticket + stream), new `backend/live_hub.py` (per-process hub polling `seq` and message ids once a second), `backend/routes/notifications.py` (old endpoints as aliases)
- `backend/routes/tracking.py` (customer `PUT/DELETE my-location`), new `GET /api/cafeteria/riders/approaching` in `backend/routes/orders.py` or a new cafeteria module
- frontend: `lib/live/useLiveStream.ts`, `lib/live/trackingStore.ts`, `components/layout/NotificationBell.tsx` (consume the shared stream; `lib/api/notifications.ts` adapter), `ShareLocationToggle.tsx`, `RidersArrivingStrip.tsx`, `CafeteriaCompactMap.tsx`, `TrackingFallbackList.tsx`

**Database changes.** None (indexes from 022/024 design; 024 not needed yet).

**Dependencies.** Phase 4, Phase 0b (host verified), D-8.

**Tasks**
1. Ticket with `aud`, `oids`, single-use `jti`; stream with cursors, re-validation, role filtering.
2. Hub and short-lived connections; per-user and per-process caps.
3. Move the notification bell to the shared stream with identical `notifications` events.
4. Customer location sharing with expiry and clearing rules.
5. Cafeteria strip and compact map (before pickup only).
6. Load test on the real host; tune threads.
7. Open the customer tracking page to all users when the gate passes.

**Risks.** Host stream limits (gate AT-LOAD-1). Notification regressions (AT-LIVE-2).

**Verification.** AT-LIVE-1 to AT-LIVE-6, AT-SEC-1 to AT-SEC-3, AT-SEC-8, AT-LOC-4, AT-LOC-5, AT-CAF-1 to AT-CAF-4, AT-LOAD-1 to AT-LOAD-3, AT-MOB-2 to AT-MOB-4, AT-UI-5.

**Acceptance.** One stream per tab; notifications unchanged; cafeteria sees approaching riders but never destination data; load test passes on the chosen host.

---

## Phase 6: chat and calling

**Objective.** Customer–rider chat with recovery and read status, sensitive-content guard, and Call Rider.

**Files**
- new: `database/migrations/024_order_messages.sql`
- new: `backend/routes/chat.py` (list, send, read, report), new `backend/chat_guard.py` (handover code, Luhn, JWT shape, password/OTP), `backend/live_hub.py` (message events), `backend/notifier.py` (new chat type, throttled), `backend/routes/tracking.py` or `orders.py` (`GET rider-contact`)
- frontend: `ChatSheet.tsx`, `QuickReplies.tsx`, `CallButton.tsx`, `RiderRow.tsx`

**Database changes.** Migration 024: `order_messages`, `order_message_reads`.

**Dependencies.** Phase 5 (stream). D-3 (admin access), D-4 (rider calls customer).

**Tasks**
1. Migration 024; send with `clientId` de-dup; assignment-aware reads.
2. Stream replay and REST catch-up; read pointers.
3. Guard and rate limits; plain-text rendering.
4. Throttled notifications without body.
5. Report flow with audited admin access.
6. Rider contact endpoint and Call button; optional rider-to-customer call per D-4.
7. Chat retention job.

**Risks.** Abuse and harassment (report + suspend). Sensitive data typed anyway in other forms (guard + education copy).

**Verification.** AT-CHAT-1 to AT-CHAT-11, AT-PHN-4 to AT-PHN-6, AT-DISP-6 (chat part), AT-RET-2, AT-AUTH-1 (complete).

**Acceptance.** Messages arrive in ≤ 2 s, survive reconnects without loss or duplicates, show read status, and refuse handover codes, card numbers, tokens and passwords; customers can call their current rider and only them.

---

## Phase 7: hardening and launch

**Objective.** Close remaining security items, finish compliance and run the full field test before general launch.

**Files.** `backend/auth.py`, `backend/routes/auth.py`, `lib/api/client.ts`, `lib/stores/auth.ts`, middleware (HttpOnly migration, security doc §7); `next.config.ts` (CSP enforced); privacy notice page; runbooks in `docs/live-tracking/`.

**Database changes.** None.

**Dependencies.** Phase 6; D-9 same-site hosting decision for cookies.

**Tasks**
1. HttpOnly cookie migration in dual mode, CSRF, then remove dual mode after one release.
2. Enforce CSP after the report-only week.
3. Privacy notice and rider consent text approved; consent version bumped.
4. Full field test (acceptance doc §17) and accessibility audit.
5. Staged rollout: one canteen → half → all, with feature flags and the incident runbook.

**Risks.** Cookie migration breaks sessions across domains (dual mode, rewrite proxy fallback). CSP blocks MapLibre workers (tested in report-only).

**Verification.** AT-SEC-9, AT-SEC-6 (enforced), full deployment smoke (acceptance doc §16), field test plan, AT-UI-5, AT-MONEY-1.

**Acceptance.** Pre-launch security checklist (security doc §13) complete; field test passes; rollout reaches all canteens without incidents.

---

## Parallel UI track (mock data, development only)

**Objective.** Let design and frontend work move ahead of the backend without any risk to production.

- Starts after Phase 0a CI exists. Uses OpenFreeMap tiles in development until Phase 2's PMTiles are ready.
- Builds the components in UI spec §10.3 against fixtures in `lib/tracking/mocks/` and the dev route `/dev/tracking-playground` with a trace player that writes only to the client store.
- Delivers: map styles, markers, route layer, bottom sheet, all customer states, rider screens, cafeteria strip, chat sheet, visual snapshots for AT-UI-1.
- **Guardrails:** mocks are imported only from the playground route; the route is disabled in production builds; CI fails if mock modules or the route appear in the production bundle (AT-SEC-10); production screens never fall back to mock data.
- Each phase wires its real API into the already-built components; the mock path stays for development and visual tests only.

## Summary timeline (indicative, one to two developers)

| Phase | Effort |
|---|---|
| 0 | 1–2 weeks (0b as soon as the host is chosen) |
| 1 | 1–2 weeks of field work, in parallel with 0 |
| 2 | 2–3 weeks |
| 3 | 2–3 weeks |
| 4 | 3 weeks |
| 5 | 2–3 weeks |
| 6 | 2 weeks |
| 7 | 2 weeks |

These are estimates without verified team size; adjust once Phase 0 shows real velocity.
