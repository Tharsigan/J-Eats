# Live tracking map rebuild: plan, self-review and what shipped

13 Dec 2026. Scope: the MapLibre live tracking map (`components/tracking/TrackingMap.tsx`) used on the
customer's tracking page, the rider's active delivery page, the canteen's orders page and the checkout
drop-off picker. The illustrated campus map (`/customer/map`, `components/map/*`, `lib/campus-map/places.ts`)
is **not touched**.

## What was wrong

| Complaint | Cause |
|---|---|
| Torch, the hostels and most places missing | The map labelled only the 11 places verified against OpenStreetMap. The other 30 places on the university map (all 10 canteens, Torch, the hostels, FMSC, courts...) had no label. |
| Green region and green dotted lines | A light-green fill over the derived campus outline, a dashed green outline, and a green "Inner Park" fill. |
| Doesn't look like a real map | No buildings or water at all: only the road lines on a beige background. |
| Rider doesn't see the canteen | No canteen is verified yet, so the server sent no pickup position: no canteen pin and no route to it. |
| Canteen can't see the rider | The server already sent the rider's position to the canteen before pickup, but the canteen page showed only a text list. |

## Plan

### Phase 1: map quality
1. **Every place gets a name.** `/api/campus/geo` `labels` now lists all 41 places from the university map:
   verified ones at their OpenStreetMap point, the rest at their georeferenced spot on the campus map
   (`georeferenced_estimate`, fitted to 7 OSM buildings, ~7 m RMS, worst ~60 m in the science block),
   flagged `approximate`. Drawing only: routing, geofences and drop-off checks still use verified places.
2. **Street-map base.** `public/campus-basemap.json` (built by `tools/campus-geo/build_basemap.py`):
   2,145 building outlines and the canals/ponds within ~275 m of campus, from OpenStreetMap via Overture.
   59 KB gzipped, static, cached, no tile server, no third party sees positions.
3. **No green.** Removed the campus fill, the dashed outline and the park fill. Nothing on the map is dashed.
4. **Uber-like themes.** Light: off-white land, light-grey buildings, white roads with soft casings, black
   route. Dark: near-black land, charcoal buildings, slate roads, white route. Roads are drawn by class
   (main roads wider). Zoom controls and attribution are restyled for dark mode.
5. **Readable labels.** Canteens (amber dot, bold) show first, then buildings, then hostels (italic), then
   courts and grounds when zoomed in. Overlapping names are dropped by importance, names never sit on a
   pin, and names cut off by the edge are hidden. Long names are shortened the way people say them (FMSC).

### Phase 2: the trip, for each role (Uber-inspired)
1. **Canteen pin for every canteen.** The server's pickup position falls back to the canteen's spot on the
   campus map when it has no verified point (`pickup.approximate = true`, shown with ≈). The route to it is
   marked approximate. Geofence auto-arrival and the 150 m "I'm at the counter" check still use only
   verified points, so an estimate can never mark a rider as arrived.
2. **Whole trip at a glance.** Before pickup, customer and rider views carry `nextRoute` (canteen to
   drop-off), drawn faint grey under the strong current leg.
3. **Rider:** a "1 Pick up from Open Canteen" card, then "2 Deliver to Sumangala Building" after pickup;
   the camera frames the rider and the current stop; after pickup the canteen pin goes away.
4. **Customer:** trip steps (Preparing / Food ready, Rider to the canteen, Picked up, On the way), the
   rider's live puck heading to the canteen and then to you, both pins and both legs before pickup.
5. **Canteen:** "Riders arriving" now has a live map with every rider heading to its counter and its own
   pin. Still never the destination or anything after pickup (server-side filter, unchanged).
6. **Hide location stays.** The rider's Pause/Stop is unchanged; customer and canteen see "paused" /
   "location hidden" and no puck.
7. **Accepting jobs is unchanged:** jobs open while the kitchen prepares, and pickup waits for "ready".

## Self-review

| Risk | Decision |
|---|---|
| Estimated canteen points could be wrong by up to ~60 m | Shown with ≈ and a note; never used for auto-arrival or the arrival distance check; route marked approximate. Verifying a canteen (admin or `campus_geo.py --load`) switches it to the exact point automatically. |
| HTML labels can be slow | 41 labels, laid out once per animation frame on move; measured once. |
| Basemap size | 59 KB gzipped, fetched once per page load and shared by every map on the page. |
| Camera fighting the user | Auto-framing stops as soon as the person drags or zooms; a "Re-centre" button brings it back. |
| Privacy | The basemap is public geography only. Role filtering is unchanged and server-side; the canteen still never receives `route`, `nextRoute`, `dropoff` or post-pickup positions (tested). |
| Changing the illustrated map by accident | No file under `components/map/` or the artwork changed. |

## Tests
- `backend/tests/test_live_tracking.py`: every place labelled (Torch, hostels), estimated canteen pin with
  no geofence, whole-trip `nextRoute` for customer and rider, canteen sees the rider but not the route.
- `tests/frontend/live-map.test.ts`: labels cover `places.ts`, no green fill or dashes, basemap holds
  no personal data, label ranking and collision, trip steps, camera leg, ≈ canteen fallback.

## Follow-ups (not in this change)
- Verify canteen counters on site and run `python campus_geo.py --load` to replace the estimates.
- Add surveyed campus footpaths (OSM has few), so walking routes cut across lawns where people do.
