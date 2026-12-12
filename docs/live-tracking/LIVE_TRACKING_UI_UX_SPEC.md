# J-Eats live tracking: UI and UX specification

Companion to `LIVE_TRACKING_FINAL_SPEC.md`. Labels: [CONFIRMED] = checked in the repository at `a4e8013`; [PROPOSED] = new design; [FIELD] = needs the campus survey.

**Scope.** This document covers the new tracking map and the screens built on it. The illustrated campus map (`/customer/map`, `CampusWorldMap.tsx`, `PlacePanel.tsx`, `lib/campus-map/places.ts`, the home preview) is **not changed** (INV-5). The tracking map is a separate component tree under `components/tracking/`.

---

## 1. Design principles

1. **Calm and premium, not busy.** One dark or light map, few colours, generous spacing, soft shadows. The map is the hero; panels never cover more than they need to.
2. **Honest.** Never show a position that is older than it looks. Animation only smooths between real fixes; it never invents movement (section 7).
3. **One glance answers one question.** Customer: "where is my food and when does it arrive?" Rider: "where do I go next and what do I do there?" Cafeteria: "who is coming and when?"
4. **Thumb-first on phones.** Primary actions sit in the bottom 40% of the screen, targets are at least 44 × 44 px.
5. **Same language as the rest of J-Eats.** Reuse the existing tokens, fonts and components; no new design system.

## 2. Tokens [CONFIRMED existing, PROPOSED additions]

Existing tokens in `app/globals.css` [CONFIRMED]: light `--bg #f6f3ec`, `--brand #17873a`, `--text #0f1d3a`; dark `--bg #0a1326`, `--surface #111e37`, `--brand #45c46c`. Fonts: Inter (body), Plus Jakarta Sans (headings), Noto Sans Tamil.

New tracking tokens [PROPOSED], added as CSS variables in a scoped stylesheet for `components/tracking/` (not changing existing values):

| Token | Dark | Light | Use |
|---|---|---|---|
| `--trk-land` | `#0A1326` | `#F6F3EC` | Map background, matches page `--bg` |
| `--trk-land-2` | `#0E1830` | `#EFEAE0` | Campus area fill |
| `--trk-building` | `#16233F` | `#E3DDD0` | Building footprints |
| `--trk-building-edge` | `#22325A` | `#D3CBBB` | Building outline (0.5 px) |
| `--trk-path` | `#2A3A60` | `#FFFFFF` | Footpaths and campus roads |
| `--trk-path-edge` | `#1A2747` | `#DCD5C7` | Path casing |
| `--trk-road` | `#33466F` | `#FFFFFF` | Public roads outside campus |
| `--trk-water` | `#0C2340` | `#CFE0E8` | Lakes, canals |
| `--trk-green` | `#10241F` | `#DDE8D3` | Grass, park areas (including Inner Park, N10) |
| `--trk-label` | `#A9B4CC` | `#4B5670` | Place labels |
| `--trk-label-halo` | `#0A1326` | `#F6F3EC` | Label halo, 1.5 px |
| `--trk-restricted` | `#3A1E2A` hatched | `#F1DADA` hatched | Restricted areas |
| `--trk-route` | `#FF8A1F` | `#F07A0A` | Active route line (orange) |
| `--trk-route-casing` | `#5A2E05` | `#FFFFFF` | Route casing |
| `--trk-route-glow` | `#FF8A1F` at 25% | none | Dark-mode glow, 8 px blur |
| `--trk-route-done` | `#3A4766` | `#C9C2B4` | Travelled part, if shown |
| `--trk-rider` | `#FF8A1F` | `#F07A0A` | Rider marker (orange) |
| `--trk-customer` | `#3B82F6` | `#2563EB` | Customer and drop-off (blue) |
| `--trk-canteen` | `#45C46C` | `#17873A` | Canteen/pickup (brand green) |
| `--trk-stale` | `#7A8499` | `#9AA1AE` | Delayed marker |
| `--trk-sheet` | `#111E37` | `#FFFFFF` | Bottom sheet surface |
| `--trk-sheet-shadow` | `0 -8px 32px rgba(0,0,0,.45)` | `0 -8px 32px rgba(15,29,58,.12)` | Sheet shadow |

All text on map and sheet must meet WCAG AA contrast (4.5:1 body, 3:1 large text and icons). The colour of a marker is never the only signal: each has a distinct shape and icon (orange scooter/bicycle/walker disc, blue person or pin, green store).

## 3. Basemap

- **Renderer:** MapLibre GL JS (current major at implementation time), loaded only on tracking pages through `next/dynamic` with `ssr: false` so it doesn't affect other pages' bundles.
- **Tiles:** self-hosted PMTiles extract of the campus and ~2 km around it; OpenFreeMap allowed only in development (API/DB spec, final spec §7.1).
- **Two styles:** `trk-dark.json` and `trk-light.json`, generated from one source with the tokens above. The style follows the app theme from `next-themes` [CONFIRMED in use]; switching theme calls `map.setStyle` with `diff: true` and keeps the camera.
- **Layers, bottom to top:** land → campus area → green → water → restricted (hatch pattern) → public roads → campus paths (casing + fill) → buildings (flat, no 3D extrusion by default; optional 15° pitch only on the customer view when the device is capable, section 9.3) → route casing → route glow (dark only) → route → drop-off/canteen markers → customer marker → rider marker → labels.
- **Labels:** English [D-11]; canteens and drop-off points always labelled at zoom ≥ 16; buildings at ≥ 17; gates at ≥ 17 with a small gate glyph. Place names come from the campus GeoJSON (DB 021), not from the illustrated map.
- **Hidden:** POIs from OSM outside the campus, transit icons, house numbers, minor road labels outside campus.
- **Bounds:** max bounds = campus polygon + 2 km; min zoom 14, max zoom 19.
- **Attribution:** "© OpenStreetMap contributors" collapsed into an ⓘ button, always reachable (licence requirement).

## 4. Markers

| Marker | Look | States |
|---|---|---|
| Rider | 40 px orange disc, white vehicle glyph (walk / bicycle / motorbike from `vehicle_mode`), 3 px white ring, soft shadow; heading wedge when speed > 1 m/s and heading accuracy is known | `live`: full colour, subtle 2 s pulse ring (disabled under reduced motion). `delayed`: grey `--trk-stale`, no pulse, label chip "45 s ago". `lost`/`paused`/`approaching_campus`/`ended`: **not drawn** (final spec §5.5). Accuracy circle drawn only when accuracy > 25 m, 10% fill. |
| Canteen (pickup) | 36 px green rounded square, store glyph, name chip | `upcoming`, `rider at counter` (green ring pulse once), `picked up` (fades to 40% for the customer) |
| Drop-off point | 36 px blue teardrop pin, person glyph, label "Drop-off · ⟨place⟩" | `selected`, `rider arrived` (blue ring) |
| Customer live position | 18 px blue dot, white ring, accuracy halo | Shown to the customer always while sharing; to the assigned rider only while the customer shares (FR-LOC-5). Never to cafeterias. |
| Gate | 20 px neutral glyph | `open` / `closed now` (struck through, from gate hours) |

Markers are DOM-free symbol layers (GeoJSON source + `icon-image`) for performance, except the rider marker which may be an HTML marker for smooth CSS transforms; either way it moves only through the animation rules in section 7.

## 5. Route line

- Orange line 5 px (dark: 4 px line + 8 px glow at 25%; light: 5 px line + 2 px white casing). Round joins and caps.
- Only the **remaining** route is drawn from the rider's current snapped position; the travelled part is not drawn (keeps the view clean).
- Before pickup: rider → canteen entrance (shown to rider; shown to customer as the remaining route to the canteen; shown to cafeteria only as the final ≤ 600 m segment within its compact map, never beyond the canteen, FR-CAF-3).
- After pickup: canteen → drop-off (shown to customer and rider; never to cafeteria).
- When the server sends `tracking.route`, the new line cross-fades over 300 ms. If the rider is more than 35 m off the route for 3 consecutive good fixes, the server re-routes (at most once per 20 s, final spec §7.4); the UI never re-routes on its own.
- Dashed orange line for "approaching campus" is **not** shown (no off-campus geometry is ever sent).

## 6. Camera

- **Sheet-aware padding:** `map.setPadding({ bottom: sheetHeight + 16, top: headerHeight + 16, left: 16, right: 16 })` whenever the sheet snaps or the window resizes, so markers are never hidden behind the sheet.
- **Default framing:** fit the rider, the next target (canteen or drop-off) and, for the customer, their own pin; max zoom 18; 600 ms ease (instant under reduced motion).
- **Follow mode** (rider view by default, customer optional): keeps the rider centred in the visible area; any user pan/zoom turns follow off and shows a "Re-centre" button (44 px, bottom-right above the sheet).
- **Stage changes** reframe once (e.g. picked up → fit canteen-to-drop-off route). No camera moves on every fix except in follow mode.
- **No auto-rotation** for customers. Rider navigation may use heading-up (toggle), default north-up.

## 7. Honest animation

- The rider marker moves only between **accepted server fixes**. On each new fix it animates from its displayed position to the new one over `min(gap, 1000 ms)`, linearly along the snapped route segment when the fix is snapped, otherwise straight.
- **No extrapolation** beyond the last fix. If no new fix arrives, the marker stops and, after 30 s server time, turns grey (`delayed`).
- The ETA counts down between updates only by real elapsed time and is clamped: it can't drop below the server's last ETA minus elapsed time and is replaced on each server update. When `delayed`, the ETA shows "about N min" and stops counting down.
- A jump > 150 m between consecutive fixes is shown without animation (cut), to avoid a fake "teleport glide".
- Under `prefers-reduced-motion: reduce` the marker jumps to new positions, pulses and camera eases are off.

## 8. Screens

### 8.1 Customer: order tracking (`/customer/orders/[id]/track`, linked from the order page)

**Layout (phone):** full-bleed map; floating header; bottom sheet with three snap points.

- **Header (floating, 56 px):** back button, order number "JE-2841", status text, overflow menu (Help, Report a problem). Translucent sheet colour with backdrop blur; falls back to solid where blur is unsupported.
- **Sheet snap points:** peek 132 px (ETA + stage + rider row), half 50% (adds journey steps and handover code), full 90% (adds order items, drop-off details, sharing controls). Drag handle plus tap-to-toggle; keyboard: handle is a button with `aria-expanded`.

**Sheet content, top to bottom:**
1. **ETA block:** large "8 min" (Plus Jakarta Sans 32/36 semibold) + "Arriving 12:46" + remaining distance "650 m". Stage line: "Kasun picked up your order". When ETA is unknown: stage text only, never "0 min".
2. **Journey stepper (9 steps from final spec §6.1)** compressed to 5 visible milestones: Order placed → Preparing → Rider on the way to canteen → Picked up → Arriving. The current step pulses once on change; completed steps are brand green; times shown under each.
3. **Rider row:** avatar/initials, name, vehicle (no ratings: J-Eats has none and this spec does not add them), buttons **Call** (phone glyph, `tel:` link, FR-PHN-5) and **Chat** (unread badge). Disabled with a reason when not applicable ("Available once a rider accepts").
4. **Handover code card** (from `out_for_delivery`): "Your handover code" with the 4 digits large, monospace, and "Only tell the rider in person when you receive your food." A "Hide" toggle. This card already exists in the order page logic; the tracking page reuses the same data and never sends the code through chat (FR-CHAT-8).
5. **Drop-off card:** place name, note, "Change drop-off" (allowed until pickup; after pickup "Contact the rider to change"), and **Share my live location** control (section 8.5).
6. **Order summary** (full snap only).

**States (each has defined copy and visuals):**

| State | Map | Sheet top |
|---|---|---|
| Placed / accepted, no rider yet | Canteen + drop-off markers, no route | "Waiting for the canteen" / "Preparing · looking for a rider" |
| No rider after alert time (D-2) | Same | Amber banner: "No rider yet. Switch to pickup or cancel for a full refund." with two buttons |
| Rider accepted, not started | Canteen + drop-off; rider not shown | "Kasun accepted · live location starts when they set off" |
| `approaching_campus` | No rider marker | "Kasun is on the way to campus · about 9 min" |
| `live`, to pickup | Rider, route to canteen | "Kasun is heading to Hela Bojun Hala · 3 min" |
| At pickup | Rider at canteen, green ring | "Kasun is at the counter" |
| `live`, to drop-off | Rider, route to drop-off | ETA block |
| At drop-off | Rider at pin, blue ring | "Kasun has arrived. Meet them at ⟨place⟩." + handover code expanded |
| `delayed` | Grey rider marker | "Location updated 45 s ago" chip under ETA |
| `lost` | No rider marker | "Last seen near Library 3 min ago" + Call/Chat emphasised |
| `paused` | No rider marker | "Kasun paused location sharing" |
| Reassigned | Old rider removed, new rider row animates in | Info banner "Your order has a new rider: Nimal" |
| Delivered | Map dims, confetti off (calm success) | "Delivered at 12:47" + receipt link; tracking ends, chat read-only after 30 min |
| Cancelled | Map dims | Cancellation reason and refund status from existing order data (unchanged logic) |
| Network offline | Last known state | Top banner "You're offline · reconnecting" (no fake movement) |

### 8.2 Rider: delivery navigation (`/courier/jobs/[id]/navigate`)

- **Pre-start checklist** (first time and whenever consent version changes): explains why location is needed, who sees it (customer and canteen before pickup; never off campus), when it stops (delivery end, cancel, release, or pause), "keep this screen open" guidance, and a **Start sharing location** button that triggers the browser permission prompt only after the explanation (FR-GPS-2). Also checks phone on file (FR-PHN-1) and vehicle mode.
- **Map:** follow mode on, rider marker, remaining route, next target. Heading-up toggle.
- **Top instruction card:** next manoeuvre from the campus router ("Turn left at Main Gate path · 120 m"), target name, distance; no turn-by-turn voice in this release.
- **Status pill (top-right):** GPS quality "GPS good ±8 m" / "GPS weak ±45 m" / "No GPS" with colour and icon; tapping opens help.
- **Stage action bar (bottom, sticky, 64 px buttons):** one primary action per stage: "I'm at the counter" → "Picked up" (uses the existing pickup action; order status rules unchanged) → "I've arrived" → "Enter handover code" (the existing completion flow, INV-2). Secondary: Call customer (only if D-4 permits and customer opted in), Chat, Pause sharing, Release job (with confirmation and reason, before pickup only).
- **Drop-off details:** place, customer note, customer live dot when shared. Shown only after acceptance (N3).
- **Keep-awake:** Screen Wake Lock API while a session is active, released on end; if unsupported, a banner asks the rider to keep the screen on. Re-acquired on `visibilitychange`.
- **Backgrounded tab:** on return, banner "Location paused while the app was in the background" and immediate fresh fix.
- **End:** after handover code success, location sharing stops immediately and a summary card shows earnings from existing data (unchanged).

### 8.3 Rider: job board changes

Open jobs show canteen name, drop-off **place name only**, route distance (real, N5) and estimated time. No coordinates, note or customer name before acceptance (N3).

### 8.4 Cafeteria: "Riders arriving" (orders board)

- **Strip** above the existing orders board: one card per order with an assigned rider, sorted by ETA. Card: initials, name, vehicle glyph, order number, item count, state chip (Not started / On the way · 4 min · 900 m / At the counter / Picked up 12:31), pickup status. Tapping highlights the matching order on the board.
- **Compact map** (toggle, collapsed by default on phones): canteen-centred, radius ~600 m, shows approaching riders only before pickup and only on campus. No drop-off, no customer, no route beyond the canteen (FR-CAF-3).
- **Arrival notification:** "Kasun is at the counter for JE-2841" (FR-CAF-4), using the existing notification UI.
- The strip refreshes from `/api/live` events; a single `GET /api/cafeteria/riders/approaching` on load.

### 8.5 Customer: drop-off picker and location sharing

- **Picker** (checkout and order page before pickup): map + list of official drop-off points (D-7) with search. Tapping a point selects it; "Drop a pin" lets the customer place a pin which the server snaps to the nearest reachable handover node within 60 m and shows as "Your rider will meet you here" (FR-LOC-2); further away shows "Pins must be near a drop-off point" and the nearest options. Optional note (≤ 140 chars) with examples "Near the blue bench". Saved addresses (existing `saved_addresses`) still work and map to a point when linked.
- **Share my live location** (FR-LOC-5): toggle with duration chips 5 / 15 / 30 min; explanation "Only your rider sees this, and only during this delivery." Active state shows a blue banner with countdown and Stop. Stops automatically at delivery, cancel or timeout.

### 8.6 Chat sheet

- Opens as a full-height sheet over the tracking page (phone) or side panel (≥ 1024 px).
- Bubbles: own messages right (brand green, white text), other left (surface colour); system lines centred, small, muted.
- Quick replies row (FR-CHAT-11). Composer: plain text, 500 char limit with counter after 400.
- **Sensitive guard warning** inline before send ("Don't share your handover code in chat. Show it in person."); the server refusal shows the same text.
- Delivery states: sending (clock), sent (tick), seen ("Seen" under the latest read message). Failed messages show "Retry".
- Reconnect: a subtle "Reconnecting…" line; on recovery, missed messages appear in order without duplicates.
- Read-only footer after the window closes: "This chat is closed. Need help? Report a problem."

### 8.7 Calling

"Call" opens `tel:+94…` directly. Before the first call per order a small sheet explains "You're calling Kasun's mobile number." Calls are not recorded or logged beyond a click event (FR-PHN-7).

## 9. Responsive and browser support

### 9.1 Breakpoints
- **< 640 px (phone):** full-bleed map, floating header, bottom sheet.
- **640–1023 px (tablet):** map with a 380 px floating left card instead of a bottom sheet in landscape; bottom sheet in portrait.
- **≥ 1024 px (desktop):** two columns: 420 px details panel (sheet content) + map; chat opens as a third panel or replaces details.

### 9.2 Supported browsers (rider and customer)
Chrome Android (last 2 major versions), Samsung Internet (last 2), Safari iOS 16.4+, Firefox Android (best effort), desktop Chrome/Edge/Firefox/Safari (customer and cafeteria). Requires WebGL; if WebGL is unavailable the page shows the **list-only fallback** (ETA, stage, rider row, chat, call) with no map.

### 9.3 Low-end devices
- Detect low-end (`navigator.hardwareConcurrency <= 4` or `deviceMemory <= 2`, or WebGL max texture < 4096): disable pitch, glow, pulse, label collision animations; cap `maxZoom` 18; set `pixelRatio` max 2.
- Tile + style + glyph budget: first map paint under 1.2 MB transferred on a cold cache; JS for the map route under 300 KB gzip excluding MapLibre.
- Target: first meaningful map paint ≤ 3 s on a mid-range Android over 4G; 50 fps pan on mid-range devices.

### 9.4 Mobile browser behaviour
- Geolocation only after a user gesture, HTTPS only.
- iOS Safari stops geolocation when backgrounded; the rider UI explains this before start (section 8.2).
- Handle `visibilitychange`, `pagehide`, and `online/offline`; the live stream reconnects with cursors (API §7).
- Safe-area insets (`env(safe-area-inset-*)`) applied to header, sheet and buttons.

## 10. Accessibility and development support

### 10.1 Accessibility
- All controls reachable by keyboard; visible focus ring (2 px brand). The map canvas has `role="application"` with an `aria-label` describing what it shows, plus the sheet text carries all information (the map is never the only source).
- One `aria-live="polite"` region announces stage changes immediately and ETA at most once a minute ("Arriving in about 6 minutes").
- Touch targets ≥ 44 px; text scales to 200% without loss; supports dark and light themes.
- Tamil and Sinhala text in labels and UI must not be clipped (test with Noto Sans Tamil, already loaded).

### 10.2 Copy rules
Short, friendly, specific. Use the rider's first name. Times in 12-hour local format (Asia/Colombo). Never say "live" when the state is delayed or lost.

### 10.3 Component list [PROPOSED]

`components/tracking/`:
`TrackingMap.tsx` (MapLibre wrapper, style, layers, padding API), `trackingStyle.ts` (dark/light style builders from tokens), `RiderMarker.tsx`, `PlaceMarkers.ts` (symbol layers), `RouteLayer.ts`, `useTrackingCamera.ts`, `useAnimatedPosition.ts` (honest animation), `BottomSheet.tsx`, `EtaBlock.tsx`, `JourneyStepper.tsx`, `RiderRow.tsx`, `HandoverCodeCard.tsx` (reuses existing code data), `DropoffCard.tsx`, `DropoffPicker.tsx`, `ShareLocationToggle.tsx`, `ChatSheet.tsx`, `QuickReplies.tsx`, `CallButton.tsx`, `GpsStatusPill.tsx`, `StageActionBar.tsx`, `RiderPreStart.tsx`, `RidersArrivingStrip.tsx`, `CafeteriaCompactMap.tsx`, `TrackingFallbackList.tsx`.
`lib/live/`: `useLiveStream.ts` (single EventSource per tab, cursors), `trackingStore.ts` (zustand, existing dependency).
`lib/tracking/`: `freshness.ts` (state from server time), `geolocation.ts` (rider watcher, filtering per final spec §5.2).

### 10.4 Mock data and the dev trace player
- UI work may start before the backend using **mock fixtures** in `lib/tracking/mocks/` and a dev-only route `/dev/tracking-playground`.
- The trace player replays recorded GPX/JSON traces into the **client store only**; it never calls `POST …/locations`.
- Excluded from production: the route file is guarded by `process.env.NODE_ENV !== "production"` and the mock modules are imported only from that route; the build check (`next build` + a grep in CI that `tracking-playground` and `mocks/` are absent from the production server bundle) enforces it.
- The existing `NEXT_PUBLIC_USE_MOCKS` switch [CONFIRMED] must be false in production; Phase 0 adds a startup assertion. Production tracking screens never fall back to mock data on error; they show the error or fallback state.

## 11. UI acceptance criteria (summary; full list in the acceptance tests doc)

- Every state in the table in section 8.1 renders with the defined copy, in dark and light themes.
- No marker is ever drawn for `lost`, `paused`, `approaching_campus` or `ended`.
- Markers are never hidden behind the sheet at any snap point.
- Cafeteria view never contains drop-off coordinates, customer position or post-pickup route (checked in DOM and network responses).
- Reduced motion disables all non-essential animation.
- Lighthouse accessibility ≥ 95 on the customer tracking page; contrast checks pass for all tokens.
