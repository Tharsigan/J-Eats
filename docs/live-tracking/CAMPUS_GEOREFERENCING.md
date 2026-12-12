# Campus georeferencing report

Generated 12 Dec 2026 from the existing J-Eats campus map and open geographic data. Data file:
`backend/data/campus_places.geojson` (plus `campus_paths.geojson`, `campus_gates.geojson`,
`campus_boundary.geojson`, `campus_restricted.geojson`). Reproduce with the scripts in `tools/campus-geo/`.

## What was used

| Source | What it gave | Reliability |
|---|---|---|
| `lib/campus-map/places.ts` | 41 places (10 canteens, 26 buildings and grounds, 2 landmarks, 3 hostels) with positions in px on the original 2000 × 1414 campus map | Positions are map art, **not coordinates** |
| OpenStreetMap, via Overture Maps release 2026-11-18.0 (read directly from its public S3 bucket; the Overpass API is blocked from this environment) | 8,025 building footprints in the area, 45 of them named; road and service-road network (165 segments); 3 gates incl. "Main Gate Entrance"; "Inner Park" and "Sri Jayewardenepura Campus Ground" | Mapped by OSM contributors; good for named features |
| Overture places | 567 points of interest | Crowd/business data, often misplaced: used only as a secondary check |

## Method

1. Matched map places to OSM features by name.
2. Fitted an **affine georeference** (scale, rotation, shift, skew) from the original map's pixels to
   real coordinates using 7 unambiguous OSM building matches: Main Library, Administration Building,
   BASHA, Department of Botany, Department of Chemistry, Wimaladharma Building, Sumangala Building.
   Outliers were removed iteratively (anything off by more than 15 m).
3. Measured the accuracy: **leave-one-out error RMS 7.4 m, worst 13.6 m.** The map's scale is
   0.64 m/px, rotated about 1° from north.
4. Independent checks that were not used in the fit: Main Gate (OSM gate) 22 m off, Campus Ground
   (OSM pitch) 6 m off, "Faculty of Applied Sciences" (POI) 16 m off. In the science block the
   illustrated map is less accurate: Zoology 46 m, Science Auditorium 59 m, Cultural Center 33 m.
5. Status rules:
   - **Verified:** an OSM feature with the same name (allowing spelling variants) lies within 50 m of
     the georeferenced map position. Its coordinates come from **OSM**, not from the map.
   - **Probable (Location not verified):** a candidate exists, but the name differs, the only source is
     a crowd POI, or it's more than 50 m away. Coordinates are withheld until you confirm.
   - **Location not verified:** no reliable reference. A georeferenced estimate is included for the
     on-site check only (±15 m near good control points, otherwise ±60 m) and is never used for
     routing, drop-off or geofences.

Pixel positions are never used as coordinates. A place gets a geometry only when it is verified.
Entrances are all "Location not verified": OSM has no entrance points for these buildings.

## Results: 12 verified, 4 probable, 26 not verified

| Type | Place | Status | Verified coordinate | Map estimate (lat, lng) | Reference feature | Note |
|---|---|---|---|---|---|---|
| canteen | Open Canteen | probable | — | 6.853385, 79.904241 (±60 m) | Open Canteen | Only a crowd-sourced POI (confidence 0.77), ~34 m from the map position; no OSM building has this name. Confirm the entrance. |
| canteen | Wala Canteen | probable | — | 6.854716, 79.905007 (±60 m) | Applied canteen | Map position is 6 m from an OSM building named 'Applied canteen'. Confirm that Wala Canteen is the canteen OSM calls 'Applied canteen'. |
| canteen | Green Canteen | not_verified | — | 6.851989, 79.904875 (±15 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| canteen | Grind Cafe | not_verified | — | 6.853231, 79.902821 (±15 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| canteen | Gym Canteen | not_verified | — | 6.852065, 79.902572 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| canteen | Hela Bojuna | not_verified | — | 6.852399, 79.904684 (±15 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| canteen | Kale Kade Canteen | not_verified | — | 6.853233, 79.902358 (±15 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| canteen | Rahula Canteen | not_verified | — | 6.854462, 79.903076 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| canteen | Sky Cafe | not_verified | — | 6.854767, 79.903781 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| canteen | Suziko | not_verified | — | 6.852376, 79.90425 (±15 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| building | Administrative Building | verified | 6.852080, 79.905030 | 6.852076, 79.905044 (±15 m) | Administration Building |  |
| building | Bandaranayake Hall (BASHA) | verified | 6.852550, 79.901970 | 6.852535, 79.901966 (±60 m) | Bandaranayke Hall BASHA |  |
| building | Cultural Center | verified | 6.853340, 79.905370 | 6.85323, 79.905651 (±15 m) | Cultural Center | The illustrated map places it ~33 m east of the OSM footprint; the OSM building is used. |
| building | Department of Botany | verified | 6.854550, 79.904360 | 6.854458, 79.904361 (±60 m) | Department of Botany | OSM has two buildings named 'Department of Botany'; this is the one the map points at (the other is ~45 m north-west). |
| building | Department of Chemistry | verified | 6.855100, 79.905190 | 6.855118, 79.905198 (±15 m) | Department of Chemistry |  |
| building | Department of Zoology | verified | 6.854930, 79.904490 | 6.854968, 79.904901 (±60 m) | Department of Zoology | The illustrated map places it ~46 m east of the OSM footprint; the OSM building is used. |
| building | Main Gate | verified | 6.853620, 79.906140 | 6.853424, 79.906134 (±15 m) | Main Gate Entrance |  |
| building | Main Library | verified | 6.852550, 79.905280 | 6.852556, 79.905271 (±15 m) | Main Library |  |
| building | Sri Jayewardenepura Campus Ground | verified | 6.852220, 79.899970 | 6.852271, 79.899971 (±60 m) | Sri Jayewardenepura Campus Ground |  |
| building | Sumangala Building | verified | 6.854120, 79.905480 | 6.854146, 79.905468 (±15 m) | Sumangamala Building | OSM spells it 'Sumangamala'. An Overture POI named 'Sumangala Building' sits ~106 m north; the OSM footprint agrees with the map, the POI does not. |
| building | Wimaladharma Building | verified | 6.853890, 79.902990 | 6.85395, 79.902993 (±60 m) | Wimaladharma Building |  |
| building | Applied Science Building | probable | — | 6.854979, 79.903575 (±60 m) | New Faculty Complex | Map position falls in OSM 'New Faculty Complex' (10 m) and 16 m from the POI 'Faculty of Applied Sciences', but a different OSM building is named 'Faculty of Applied Science' (~150 m east). Confirm which building the map means. |
| building | Science Auditorium | probable | — | 6.854837, 79.904175 (±60 m) | Science Auditorium | OSM building with the same name is ~59 m from the map position, more than the 50 m the georeference can explain. Confirm. |
| building | Basketball Court | not_verified | — | 6.852037, 79.901785 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| building | Career Guidance Unit | not_verified | — | 6.853348, 79.902927 (±15 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| building | Ehala Wala | not_verified | — | 6.854625, 79.905405 (±15 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| building | Faculty of Computing | not_verified | — | 6.854264, 79.90489 (±60 m) | Faculty of Humanities and Social Sciences | The map position falls inside the OSM building named 'Faculty of Humanities and Social Sciences'. Confirm which is right. |
| building | Faculty of Graduate Studies | not_verified | — | 6.852958, 79.903048 (±15 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| building | Faculty of Management Studies and Commerce | not_verified | — | 6.852627, 79.904271 (±15 m) | Faculty of Management Studies and Commerce | Only a POI, ~54 m from the map position; no OSM footprint has this name. |
| building | Gymnasium | not_verified | — | 6.851725, 79.902556 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| building | Hadhawila | not_verified | — | 6.851937, 79.904446 (±15 m) | Open Air Arena | The map position falls inside the OSM feature 'Open Air Arena'. Confirm whether Hadhawila is the open-air arena. |
| building | Medical Centre | not_verified | — | 6.853113, 79.901337 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| building | New FMSC Building | not_verified | — | 6.852993, 79.903431 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| building | Swimming Pool | not_verified | — | 6.851619, 79.902143 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| building | Tennis Court | not_verified | — | 6.85204, 79.902306 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| building | Torch | not_verified | — | 6.853116, 79.905655 (±15 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| building | Upper Ground | not_verified | — | 6.852267, 79.900897 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| building | Volleyball Court | not_verified | — | 6.852044, 79.902063 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| hostel | Darmapala Girls Hostel | not_verified | — | 6.851585, 79.903086 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| hostel | Piyarathana Hostel | not_verified | — | 6.852071, 79.899117 (±60 m) | — | No named feature in OpenStreetMap or Overture. The estimate comes only from the georeferenced illustrated map and must be confirmed on site. |
| hostel | Soratha Girls Hostel | not_verified | — | 6.852002, 79.903133 (±60 m) | Soratha Mandiraya | The OSM building 'Soratha Mandiraya' is ~159 m from the map's Soratha Girls Hostel, so it is probably a different building. |

Inner Park (OSM park) is added as a label-only area (finding N10).

## What you need to check on site

Only these, and for each one you just confirm or correct the estimate (open it in any map app):

1. **The 10 canteens' customer entrances.** None has a named OSM feature apart from the Wala Canteen
   candidate ("Applied canteen", 6 m) and an Open Canteen POI (34 m). These matter most because riders
   collect here.
2. **The 4 probable matches:** Wala Canteen = "Applied canteen"? Which building is the Applied Science
   Building? Science Auditorium and Open Canteen positions.
3. **Conflicts:** Faculty of Computing (the map points at the OSM "Faculty of Humanities and Social
   Sciences" building), Hadhawila (the map points at "Open Air Arena"), Soratha Girls Hostel, FMSC.
4. **Drop-off points** (decision D-7): none exist in any data source yet.
5. **Gate opening hours** and **restricted areas** (decision D-6).

The other buildings are needed only as map labels, so their estimates can stay unverified.

## Limits

- OSM has very few campus footpaths, so routes follow roads and service roads until surveyed paths
  are added to `campus_paths.geojson`.
- There is no official campus boundary in OSM. `campus_boundary.geojson` is a derived, slightly
  generous outline, used only to hide off-campus rider positions.
- Data © OpenStreetMap contributors (ODbL), via the Overture Maps Foundation. The map must show this
  attribution.
