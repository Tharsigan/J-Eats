# Live tracking: what is built (12 Dec 2026)

This records what the code does now against the roadmap
([LIVE_TRACKING_IMPLEMENTATION_ROADMAP.md](LIVE_TRACKING_IMPLEMENTATION_ROADMAP.md)).
Decisions D-1 … D-13 use the spec's recommended answers until the owner decides otherwise.

## Done

| Phase | What | Where |
|---|---|---|
| 0 | Production safety (debug off, gunicorn + worker processes, headers, heartbeats, backups) | merged in PR #48 |
| 1–2 | Campus georeferenced from the illustrated map against OpenStreetMap; verified points only | `backend/data/*.geojson`, [CAMPUS_GEOREFERENCING.md](CAMPUS_GEOREFERENCING.md) |
| 2 | Campus router (A* over OSM roads/paths), on-campus test, restricted areas, `/api/campus/geo` | `backend/campus_geo.py`, `backend/geo.py` |
| 2 | Tracking map with no third-party tiles (MapLibre GL 5), light and dark | `components/tracking/TrackingMap.tsx` |
| 3 | Early dispatch (`job_open_status`), real job distance, drop-off points at checkout and change before pickup, rider phone required, release before pickup, no-rider alert, pickup timer from "ready" | `order_flow.py`, `dispatch.py`, `routes/courier.py`, `routes/orders.py`, `background.py` |
| 4 | Rider GPS sharing: consent, batching, offline queue, wake lock, validation (clock offset, late fixes, campus clipping, accuracy, speed with re-anchoring), geofence arrival (informational), rerouting, ETA, retention | `backend/tracking.py`, `lib/hooks/useGpsSharing.ts`, `components/tracking/RiderLiveSharing.tsx` |
| 5 | Customer live view, call the rider (logged), share my location 5/15/30 min, one SSE stream per page | `routes/tracking.py`, `routes/live.py`, `live_hub.py`, `components/tracking/CustomerLiveTracking.tsx`, `lib/hooks/useLiveOrder.ts` |
| 6 | Customer-rider chat with sensitive-content guard, read receipts, idempotent sends, retention | `backend/chat.py`, `routes/chat.py`, `components/tracking/OrderChat.tsx` |
| 6 | Cafeteria "Riders arriving" strip (never the destination) | `components/tracking/RidersArriving.tsx` |

Invariant kept: GPS never changes an order's status or money. Only the handover code completes a
delivery (`tests/test_live_tracking.py::test_gps_never_completes_or_pays`).

## Turning it on

* Backend: run `python migrate.py` (021–024). Copy the verified places into the database once:
  `python campus_geo.py --load` or `POST /api/admin/campus/load` as an admin. Only the 12 verified
  places get coordinates; canteens marked "Location not verified" stay without until surveyed
  (`PUT /api/admin/campus/locations/<id>/geo`). Mark drop-off points with `isDropoff: true`.
* Frontend: tracking follows the real API only. With `NEXT_PUBLIC_USE_MOCKS=false` it is on; in the
  browser demo it stays off, because live tracking must never show made-up
  positions; the demo still draws the campus map from `public/campus-geo.json` (geography only).
  `NEXT_PUBLIC_LIVE_FEATURES=...,tracking` turns it on alongside other live features.
* Optional: `NEXT_PUBLIC_MAP_STYLE_URL` for a full basemap (for example a self-hosted PMTiles style).
  Add its origin to the CSP in `next.config.ts` when you set it.
* Riders without a phone number must add one (rider dashboard) before accepting jobs. The seed's demo
  riders have none, so set one when testing locally.

## Not done yet (honest list)

* **On-site survey** of canteen entrances and drop-off points (roadmap Phase 1). Until then most canteens
  have no coordinates, so their jobs show "distance not known" and no route; the rider still appears on
  the customer's map.
* **Phase 7 hardening:** moving the sign-in token to an HttpOnly cookie with CSRF protection, and switching
  the CSP from report-only to enforced, are not done. Both touch every API call and need their own
  review and testing on the real host.
* **Load test on the production host** (300 open streams) and the hosting decision (Phase 0b).
* **Admin screen** for placing points on the map: the API exists (`/api/admin/campus/...`), the UI does not.
* Third-party public tracking links stay postponed, as agreed.
