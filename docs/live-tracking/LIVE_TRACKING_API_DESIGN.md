# J-Eats live tracking: API design

Version 1.0, 12 Dec 2026 · Baseline `main` at `a4e8013` · Companion to `LIVE_TRACKING_FINAL_SPEC.md`

## 1. Conventions

- Base path `/api`. JSON bodies; camelCase fields (as existing endpoints). Errors use the existing shape `{"error": "message"}` plus optional `"code"`. Each new module documents its routes in its docstring, as the codebase does.
- Auth: existing JWT bearer + `require_role(...)` [CONFIRMED `auth.py`]. Suspended, unapproved and revoked users are already refused there.
- **Order access helper** `order_access(user, order_id) -> "customer" | "rider" | "cafeteria" | "admin" | None`, used by every order-scoped endpoint in this document:
  - `customer`: `orders.customer_id = user.id`
  - `rider`: `courier_jobs.courier_id = user.id AND courier_jobs.status IN ('accepted','picked')` for that order (current assignment only)
  - `cafeteria`: `orders.vendor_id = user.vendor_id`
  - `admin`: role admin (reads audited where noted)
  - otherwise `None` → **404 "Order not found."** (never 403, so order ids can't be probed)
- Times are ISO 8601 UTC. Coordinates are decimal degrees with 6 decimals (5 for cafeteria views).
- Rate limits use `security.retry_after` DB buckets (429 + `Retry-After`) except location posts (in-memory per process; documented multiplier).
- **Existing endpoints keep their contracts.** Changes to existing ones are listed in §8.

## 2. Campus geography

### `GET /api/campus/geo` (public)
Cached (`Cache-Control: public, max-age=3600`, `ETag` = data version).
```json
{
  "version": "2026-12-20.1",
  "bounds": [79.9, 6.85, 79.91, 6.86],          // example shape only; real values from the survey
  "boundary": { "type": "Polygon", "coordinates": [[...]] },
  "places": [
    { "id": "loc_rahula", "placeKey": "rahula-canteen", "name": "Rahula Canteen", "kind": "cafeteria",
      "vendorId": "v_raahula", "lat": 0, "lng": 0, "entrance": { "lat": 0, "lng": 0 }, "labelRank": 2 },
    { "id": "loc_soratha_dp2", "name": "Soratha Girls Hostel – Drop-off point 2", "kind": "pickup",
      "isDropoff": true, "lat": 0, "lng": 0, "labelRank": 2 }
  ],
  "areas": [ { "name": "Inner Park", "labelRank": 1, "geometry": { "type": "Polygon", "coordinates": [[...]] } } ]
}
```
Only rows with surveyed coordinates are returned. The path network itself is **not** exposed (routes are returned per delivery).

### `POST /api/campus/dropoff/resolve` (customer)
Snap a customer pin to the nearest reachable handover node (FR-LOC-2). Rate limit 30/10 min.
- Request: `{ "lat": 6.85…, "lng": 79.90… }`
- 200: `{ "lat": …, "lng": …, "snappedM": 18, "nearestPlace": { "id": "loc_…", "name": "Main Library" } }`
- 422 `{ "error": "That spot is outside the campus.", "code": "outside_campus" }` · 422 `code: "restricted_area"` · 422 `code: "no_access_point"` (nothing reachable within 60 m)

## 3. Rider tracking

All require `require_role("courier")` and `order_access == "rider"` for the job's order unless stated.

| Method & path | Purpose | Request | Success | Errors |
|---|---|---|---|---|
| `GET /api/courier/jobs/<jobId>/tracking` | Navigation data | — | `200 TrackingRiderView` (§3.1) | 404 not own job |
| `POST /api/courier/jobs/<jobId>/tracking/start` | Start journey (consent) | `{ "consent": true, "consentVersion": "2026-12-v1" }` | `201 TrackingRiderView` (idempotent: returns the active session with 200) | 400 no consent / old version · 409 `job_not_active` · 409 `phone_required` |
| `PATCH /api/courier/jobs/<jobId>/tracking` | Pause / resume / stop | `{ "state": "active" \| "paused" \| "stopped" }` | `200 TrackingRiderView` | 409 `session_not_active` |
| `POST /api/courier/jobs/<jobId>/locations` | Location batch | `{ "fixes": [ { "lat", "lng", "accuracy", "speed"?, "heading"?, "ts" } ] }` (1–10; `ts` = device epoch ms) | `200 { "accepted": 3, "results": [ { "i": 0, "status": "accepted" \| "late" \| "duplicate" \| "low_accuracy" \| "outside_campus" \| "speed_jump_candidate" } ], "stage", "remainingM", "etaAt", "nextIntervalS", "gpsState" }` | 400 malformed · 409 `session_not_active` · 429 (more than 1 request per 2 s) |
| `POST /api/courier/jobs/<jobId>/arrived` | Manual arrival | `{ "at": "pickup" \| "dropoff" }` | `200 TrackingRiderView` (flag `manual_arrival`) | 409 wrong stage |
| `POST /api/courier/jobs/<jobId>/release` | Give up before pickup (B12) | `{ "reason"?: string ≤ 200 }` | `200 { "ok": true }`: job → open, `job_offers.response='released'`, session ended `job_lost` | 409 already picked / not own |

Rules:
- `start` requires: rider approved (existing), job `accepted` or `picked`, valid E.164 phone when `require_rider_phone`.
- Body size limit 16 KB on these routes.
- `/locations` never locks the order row (spec §6.5); validation per spec §5.3.

### 3.1 `TrackingRiderView`
```json
{
  "sessionId": "trk_…", "status": "active", "stage": "to_pickup", "assignmentNo": 1,
  "pickup":  { "name": "Rahula Canteen", "lat": 0, "lng": 0, "geofenceM": 40 },
  "dropoff": { "name": "Soratha Girls Hostel – Drop-off point 2", "lat": 0, "lng": 0, "note": "Room 214, ring twice" },
  "customerShared": { "lat": 0, "lng": 0, "accuracyM": 12, "receivedAt": "…", "until": "…" },
  "route": { "version": 3, "geometry": { "type": "LineString", "coordinates": [[…]] }, "distanceM": 820,
             "approximateSegments": [] },
  "remainingM": 640, "etaAt": "2026-12-20T07:12:00Z",
  "guidance": [ { "text": "Turn left at Inner Park path", "inM": 120 } ],
  "settings": { "intervalMovingS": 5, "intervalIdleS": 15 },
  "foodReadyInMin": 4, "orderStatus": "preparing", "cashFeeToCollect": 50.0
}
```
`dropoff` and `customerShared` are present only while the job is `accepted`/`picked` for this rider. `cashFeeToCollect` mirrors the existing cash-fee data (unchanged money logic).

## 4. Customer

All require `require_role("customer")` and `order_access == "customer"`.

| Method & path | Purpose | Request | Success | Errors |
|---|---|---|---|---|
| `GET /api/orders/<orderId>/tracking` | Snapshot for the tracking page | — | `200 TrackingCustomerView` (§4.1) | 404 |
| `GET /api/orders/<orderId>/rider-contact` | Rider phone (FR-PHN-5) | — | `200 { "name": "Kasun Perera", "phone": "+94771234567", "tel": "tel:+94771234567" }`; logged with `log_event` | 404 when no active assignment (accepted/picked) |
| `PUT /api/orders/<orderId>/my-location` | Share my location with my rider (FR-LOC-5) | `{ "lat", "lng", "accuracy", "minutes": 5 \| 15 \| 30 }` (first call sets the window; later calls update the position, max 1 per 10 s) | `200 { "sharedUntil": "…", "visibleTo": "rider" }` | 409 no active rider · 422 `outside_campus` · 429 |
| `DELETE /api/orders/<orderId>/my-location` | Stop sharing | — | `200 { "ok": true }` (position cleared immediately) | 404 |

### 4.1 `TrackingCustomerView`
```json
{
  "orderId": "JE-2841", "orderStatus": "out_for_delivery", "stage": "to_dropoff",
  "gpsState": "live",                         // not_started | approaching_campus | live | delayed | lost | paused | ended
  "rider": { "name": "Kasun Perera", "initials": "KP", "vehicleMode": "bicycle", "avatarUrl": null },
  "riderPosition": { "lat": 0, "lng": 0, "accuracyM": 9, "heading": 210, "receivedAt": "…" },   // null unless live/delayed
  "lastSeenNear": null,                       // place name when lost
  "pickup": { "name": "Rahula Canteen", "lat": 0, "lng": 0, "pickedUpAt": "…" },
  "dropoff": { "name": "Soratha Girls Hostel – Drop-off point 2", "lat": 0, "lng": 0 },
  "route": { "version": 3, "geometry": { … }, "distanceM": 820, "travelledM": 180 },
  "remainingM": 640, "etaAt": "…", "etaMinutes": 7,
  "steps": [ { "key": "prepared", "at": "…" }, { "key": "picked_up", "at": "…" }, { "key": "on_the_way", "at": "…" }, { "key": "arrived", "at": null } ],
  "canCall": true, "unreadMessages": 1,
  "myLocationShare": { "until": null },
  "seq": 1842, "lastMessageId": 9931
}
```
The handover code stays in the existing order payload (`GET /orders/<id>`, `show_code` for the customer [CONFIRMED `orders.py:496-504`]). It is never in tracking events.

## 5. Cafeteria

`require_role("cafeteria")`; vendor match through `_vendor_or_404` semantics.

### `GET /api/cafeteria/riders/approaching`
One call for the whole board (FR-CAF-1).
```json
[ { "orderId": "JE-2841", "items": 3, "rider": { "name": "Kasun Perera", "initials": "KP", "vehicleMode": "bicycle" },
    "state": "on_the_way",                  // not_started | approaching_campus | on_the_way | at_counter | picked_up
    "etaToPickupMin": 3, "distanceToPickupM": 450,
    "position": { "lat": 0, "lng": 0 },     // only before pickup, only on campus, 5 decimals
    "pickedUpAt": null, "destinationPlace": "Soratha Girls Hostel" } ]
```
Never includes `drop_lat/lng`, `drop_note`, customer shared position, route or phone numbers.

## 6. Chat

Participants only: `order_access in ("customer", "rider")`. Riders see only their own assignment's messages plus system lines.

| Method & path | Request | Success | Errors |
|---|---|---|---|
| `GET /api/orders/<orderId>/messages?after=<id>&limit=50` | — | `200 { "messages": [Message], "readUpTo": { "me": 9925, "other": 9931 } }` | 404 |
| `POST /api/orders/<orderId>/messages` | `{ "body": "I'm at the side gate", "clientId": "uuid", "kind"?: "text" \| "quick" }` | `201 Message` (or `200` with the existing message for a repeated `clientId`) | 409 `conversation_closed` · 422 `sensitive_content` (handover code, card number, token, password/OTP) · 422 length · 429 |
| `POST /api/orders/<orderId>/messages/read` | `{ "lastId": 9931 }` | `200 { "lastReadId": 9931 }` | 404 |
| `GET /api/messages/unread` | — | `200 { "orders": [ { "orderId": "JE-2841", "unread": 2 } ] }` | — |
| `POST /api/orders/<orderId>/messages/report` | `{ "note"?: string }` | `201` creates a delivery problem with the transcript reference | 404 |

`Message`: `{ "id": 9931, "orderId": "JE-2841", "senderRole": "courier", "mine": false, "kind": "text", "body": "…", "createdAt": "…" }`. Bodies are plain text; clients render them as text only.

## 7. Unified live stream

### 7.1 Ticket: `POST /api/live/ticket`
`require_auth`. Request: `{ "orders": ["JE-2841"] }` (0–5 orders the tab wants to follow). Each order is checked with `order_access`; refused ones are dropped (listed in the response). Response: `{ "ticket": "<jwt>", "expiresIn": 60, "orders": ["JE-2841"], "refused": [] }`.
Ticket claims: `aud: "jeats:live"`, `typ: "live-stream"`, `sub`, `ver` (token_version), `oids`, `jti`, `exp` (60 s). The `jti` is single-use (kept in memory per process for 60 s; a second use within the same process is refused).

The existing `POST /api/notifications/stream-ticket` and `GET /api/notifications/stream` stay as **compatibility aliases** for one release (they behave like `/api/live` with no orders).

### 7.2 Stream: `GET /api/live?ticket=…&since=<cursor>`
Public route (the ticket is the credential), like the existing notification stream. `since` is an opaque, URL-safe JSON cursor from the last event (`{"n":"<latestNotificationId>","t":{"JE-2841":1842},"m":{"JE-2841":9931}}`).

Server behaviour:
- Holds **no DB connection while waiting**; borrows one per check and closes it.
- Waits on the per-process hub (tracking `seq`, new messages) and on `notifier.signal` (notifications).
- Re-checks the user (suspended, signed out, token version) and `order_access` for each followed order on every wake; a lost right ends that order's events with `tracking.ended {reason: "access"}`.
- Lifetime `LIVE_STREAM_SECONDS` (300); keep-alive comment every 15 s; `retry: 5000`; headers `Cache-Control: no-cache, no-transform`, `X-Accel-Buffering: no`.

### 7.3 Events

Every event has `id: <cursor>` (the updated cursor) so the client can reconnect with `since`.

| Event | Data | Sent to |
|---|---|---|
| `hello` | `{ "user": "…", "orders": [...], "serverTime": "…" }` | all |
| `notifications` | `{ "unread": 3, "latestId": "ntf_…" }` (**same name and shape as today**) | all |
| `tracking.snapshot` | Full `TrackingCustomerView` / rider view / cafeteria row for that order, filtered by view | per followed order, on connect and after a gap |
| `tracking.location` | `{ "orderId", "seq", "position": {lat,lng,accuracyM,heading} \| null, "gpsState", "receivedAt", "remainingM", "etaAt" }` | customer; cafeteria only before pickup; rider (own) |
| `tracking.stage` | `{ "orderId", "seq", "stage", "orderStatus", "at" }` | customer, rider, cafeteria |
| `tracking.route` | `{ "orderId", "seq", "version", "geometry", "distanceM" }` | customer, rider (cafeteria never) |
| `tracking.customer_location` | `{ "orderId", "seq", "position" \| null, "until" }` | **rider only** |
| `tracking.ended` | `{ "orderId", "reason": "delivered" \| "cancelled" \| "job_lost" \| "rider_stopped" \| "access" }` | all viewers of that order |
| `chat.message` | `Message` | customer, current rider |
| `chat.read` | `{ "orderId", "userRole", "lastReadId" }` | the other participant |
| `bye` | `{ "reason": "reconnect" \| "signed-out" }` (**same as today**) | all |

Recovery rules: on connect with `since`, the server sends missed `chat.message` events with `id > m[order]` (up to 200; beyond that, `tracking.snapshot` + client REST catch-up), and a `tracking.snapshot` if `t[order]` is behind (locations are "latest wins"; intermediate fixes are not replayed). The client always runs `GET …/messages?after=` after a reconnect and on `visibilitychange → visible`, and de-duplicates by message id.

## 8. Changes to existing endpoints

| Endpoint | Change | Compatibility |
|---|---|---|
| `POST /api/auth/register` | Riders must send `phone`; validated and stored E.164 | Customer and cafeteria unchanged |
| `PATCH /api/auth/me` | Phone validated/normalized; riders can't clear it | Same response shape |
| `POST /api/orders` | Accepts `dropLocationId` and/or `dropPin {lat,lng}` (resolved server-side) and `dropNote`; `destination` text still accepted and still shown to riders | Old clients that send only `destination` still work (no coordinates; tracking shows the route as unavailable) |
| `POST /api/courier/jobs/<id>/accept` | 409 `phone_required` when the rider lacks a valid phone | — |
| `GET /api/courier/jobs` | Open jobs return place name only (no coordinates, no customer note); `distanceM` = real route distance; `foodReadyInMin` | Field names unchanged |
| `GET /api/orders/<id>` (rider viewing an open job) | No drop coordinates or note until accepted (N3) | — |
| Cafeteria orders list | Destination shown as place name only (FR-CAF-3) | — |
| `GET /api/health` | Add `/api/health/live`: `{ "backgroundLastPassAt", "mailerLastPassAt", "openStreams", "activeSessions", "rejectedFixRate5m" }` (admin or internal token) | New |

## 9. Rate limits

| Bucket | Limit | Store |
|---|---|---|
| `location_post_rider` | 1 request / 2 s, burst 3 | In memory per process |
| `my_location_customer` | 1 / 10 s | In memory |
| `message_user_order` | 10 / min | DB |
| `message_user_day` | 150 / day | DB |
| `rider_contact_user` | 10 / hour | DB |
| `live_ticket_user` | 60 / 10 min | DB |
| `dropoff_resolve_user` | 30 / 10 min | DB |
| `report_user` | 5 / hour | DB |

## 10. Error codes (new)

`phone_required`, `job_not_active`, `session_not_active`, `outside_campus`, `restricted_area`, `no_access_point`, `conversation_closed`, `sensitive_content`, `stale_consent`.
