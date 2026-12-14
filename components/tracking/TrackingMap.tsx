"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import { getCampusBasemap, type CampusGeo, type LatLng } from "@/lib/api/tracking";
import {
  MAJOR_ROADS,
  MAP_PALETTE,
  MINOR_ROADS,
  boundsOf,
  duplicateLabels,
  placeLabels,
  labelMinZoom,
  labelRank,
  shortName,
  type Box,
  type MapTheme,
} from "@/lib/tracking/mapModel";
import { LocateFixed, Tag } from "lucide-react";
import { useTheme } from "next-themes";
import { memo, useEffect, useMemo, useRef, useState } from "react";
import type { GeoJSONSource, Map as MlMap, Marker } from "maplibre-gl";

/**
 * Live delivery map (MapLibre GL), drawn like a street map: building outlines and water
 * (public/campus-basemap.json), roads by class, and the name of every place on the university's
 * campus map. No tile server is needed, so no third party learns where riders or customers are.
 * Set NEXT_PUBLIC_MAP_STYLE_URL to a MapLibre style to draw a full basemap underneath instead.
 *
 * Every role uses this one map: the customer follows the rider to the canteen and then to them,
 * the rider sees the canteen first and then the drop-off, and the canteen sees riders coming.
 * The illustrated campus map (/customer/map) is a separate component and is not affected.
 */
export type MapPoint = LatLng & { name?: string | null };
export type RiderPoint = LatLng & { accuracyM?: number | null; heading?: number | null };

export type TrackingMapProps = {
  geo: CampusGeo | undefined;
  rider?: RiderPoint | null;
  riderLabel?: string;
  /** Several riders at once (the canteen's view). */
  riders?: (RiderPoint & { id: string; label: string })[];
  pickup?: MapPoint | null;
  dropoff?: MapPoint | null;
  customer?: (LatLng & { accuracyM?: number | null }) | null;
  route?: [number, number][] | null;
  routeApproximate?: boolean;
  /** The leg after this one (canteen -> customer), drawn faint. */
  nextRoute?: [number, number][] | null;
  /** Frame the rider and this place; the trip's current leg. */
  follow?: "pickup" | "dropoff" | "all";
  /** The canteen of this trip: its name is never hidden by others. */
  focusVendorId?: string | null;
  className?: string;
  /** Pick a drop-off point by tapping the map (checkout). */
  onPick?: (p: LatLng) => void;
  /** Move the view to this spot (e.g. a search result). */
  focus?: LatLng | null;
};

type Ml = typeof import("maplibre-gl");
type Side = "right" | "left" | "above" | "below";
type MapWithLib = MlMap & { _ml?: Ml };

const STYLE_URL = process.env.NEXT_PUBLIC_MAP_STYLE_URL ?? "";

// The map library is loaded once per page and shared by every map, and starts loading as soon as a
// map is on screen, alongside the campus data instead of after it.
let maplibreLoad: Promise<Ml> | null = null;
function loadMaplibre(): Promise<Ml> {
  maplibreLoad ??= import("maplibre-gl")
    .then((m) => m.default as unknown as Ml)
    .catch((err: unknown) => {
      maplibreLoad = null;
      throw err;
    });
  return maplibreLoad;
}
const EMPTY = { type: "FeatureCollection" as const, features: [] };

function campusBounds(geo: CampusGeo | undefined): [[number, number], [number, number]] | undefined {
  const pts: LatLng[] = [];
  const walk = (c: unknown): void => {
    if (Array.isArray(c) && typeof c[0] === "number") pts.push({ lng: c[0] as number, lat: c[1] as number });
    else if (Array.isArray(c)) c.forEach(walk);
  };
  geo?.boundary.forEach((g) => walk((g as { coordinates?: unknown }).coordinates));
  return boundsOf(pts) ?? undefined;
}

function el(html: string, className = "") {
  const d = document.createElement("div");
  d.className = className;
  d.innerHTML = html;
  return d;
}

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// One look per party, the same on every map: the canteen (food), the person who ordered (their
// drop-off and their own position) and the rider (a motorbike).
const svg = (body: string, size = 16) =>
  `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
const FOOD_SVG = svg('<path d="M4 3v6a3 3 0 0 0 3 3v9"/><path d="M10 3v6a3 3 0 0 1-3 3"/><path d="M7 3v6"/><path d="M19 15V3a4 4 0 0 0-4 4v6a2 2 0 0 0 2 2h2v6"/>');
const PERSON_SVG = svg('<circle cx="12" cy="7.5" r="3.8"/><path d="M4.5 21a7.5 7.5 0 0 1 15 0"/>');
const PERSON_SMALL_SVG = svg('<circle cx="12" cy="7.5" r="3.8"/><path d="M4.5 21a7.5 7.5 0 0 1 15 0"/>', 11);
// Motorbike: Lucide's "motorbike" icon (ISC licence).
const BIKE_SVG = svg(
  '<path d="m18 14-1-3"/><path d="m3 9 6 2a2 2 0 0 1 2-2h2a2 2 0 0 1 1.99 1.81"/><path d="M8 17h3a1 1 0 0 0 1-1 6 6 0 0 1 6-6 1 1 0 0 0 1-1v-.75A5 5 0 0 0 17 5"/><circle cx="19" cy="17" r="3"/><circle cx="5" cy="17" r="3"/>',
  19,
);
const ARROW_SVG =
  '<svg viewBox="0 0 12 8" width="12" height="8" aria-hidden="true"><path d="M6 0l6 8H0z" fill="currentColor"/></svg>';

function pinHtml(kind: "pickup" | "dropoff", name?: string | null) {
  const icon =
    kind === "pickup"
      ? `<span class="jm-pin-icon jm-pickup">${FOOD_SVG}</span>`
      : `<span class="jm-pin-icon jm-dropoff">${PERSON_SVG}</span>`;
  const title = kind === "pickup" ? "Pickup" : "Drop-off";
  const chip = name
    ? `<span class="jm-chip"><span class="jm-chip-k">${title}</span>${esc(shortName(name))}</span>`
    : "";
  return `<div class="jm-pin">${chip}${icon}</div>`;
}

function riderHtml(label: string) {
  return `<div class="jm-rider"><span class="jm-pulse"></span><span class="jm-arrow">${ARROW_SVG}</span><span class="jm-puck">${BIKE_SVG}</span><span class="jm-rider-label">${esc(label)}</span></div>`;
}

/** Re-renders only when its props change, not with every status line of the page around it. */
export const TrackingMap = memo(function TrackingMap(props: TrackingMapProps) {
  const { geo, rider, riders, pickup, dropoff, customer, route, routeApproximate, nextRoute, follow, focusVendorId, className, onPick, riderLabel, focus } = props;
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<MapWithLib | null>(null);
  const markers = useRef<Record<string, Marker>>({});
  const glides = useRef<Record<string, number>>({});
  const labelEls = useRef<{ id: string; rank: number; minZoom: number; lngLat: [number, number]; el: HTMLElement; text?: HTMLElement; w: number; h: number }[]>([]);
  const userMoved = useRef(false);
  const [moved, setMoved] = useState(false);
  // Place names can be hidden for a clean map; the choice is kept for next time.
  const [names, setNames] = useState(() => typeof window === "undefined" || window.localStorage.getItem("jeats-map-names") !== "off");
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState("");
  const { resolvedTheme } = useTheme();
  const theme: MapTheme = resolvedTheme === "dark" ? "dark" : "light";
  const pickRef = useRef(onPick);
  const layoutRef = useRef<() => void>(() => {});
  useEffect(() => {
    pickRef.current = onPick;
  });

  // Start fetching the map library and the basemap at once, while the campus data is still loading.
  useEffect(() => {
    void loadMaplibre().catch(() => {});
    void getCampusBasemap();
  }, []);

  // Create the map once the campus data is here.
  useEffect(() => {
    if (!geo || !box.current || map.current) return;
    let cancelled = false;
    void (async () => {
      try {
        const [maplibre, base] = await Promise.all([loadMaplibre(), getCampusBasemap()]);
        if (cancelled || !box.current) return;
        const c = MAP_PALETTE[theme];
        const m: MapWithLib = new maplibre.Map({
          container: box.current,
          style: STYLE_URL || { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": c.bg } }] },
          // Phones frame the canteens (the whole campus would be tiny); wider screens the whole campus.
          bounds:
            box.current.clientWidth < 600
              ? (boundsOf(geo.labels.filter((l) => l.category === "canteen")) ?? campusBounds(geo))
              : campusBounds(geo),
          fitBoundsOptions: { padding: box.current.clientWidth < 600 ? 28 : 16, maxZoom: 16.4 },
          attributionControl: { compact: true, customAttribution: geo.attribution },
          maxZoom: 19.5,
          minZoom: 14,
          dragRotate: false,
          pitchWithRotate: false,
          touchPitch: false,
        });
        m._ml = maplibre;
        m.addControl(new maplibre.NavigationControl({ showCompass: false }), "top-right");
        m.on("load", () => {
          m.addSource("base", { type: "geojson", data: base });
          m.addSource("paths", { type: "geojson", data: geo.paths });
          m.addSource("next", { type: "geojson", data: EMPTY });
          m.addSource("route", { type: "geojson", data: EMPTY });
          const width = (a: number, b: number) => ["interpolate", ["exponential", 1.6], ["zoom"], 14, a, 19, b] as unknown as number;
          const cls = (list: string[]) => ["in", ["get", "class"], ["literal", list]] as unknown as boolean;
          const notIn = ["!", ["in", ["get", "class"], ["literal", [...MAJOR_ROADS, ...MINOR_ROADS]]]] as unknown as boolean;
          if (!STYLE_URL) {
            m.addLayer({ id: "water", type: "fill", source: "base", filter: ["==", ["get", "kind"], "water"], paint: { "fill-color": c.water } });
            m.addLayer({ id: "waterway", type: "line", source: "base", filter: ["==", ["get", "kind"], "waterway"], paint: { "line-color": c.water, "line-width": width(1, 5) } });
            m.addLayer({
              id: "buildings",
              type: "fill",
              source: "base",
              filter: ["==", ["get", "kind"], "building"],
              paint: { "fill-color": ["case", ["get", "campus"], c.buildingCampus, c.building], "fill-outline-color": c.buildingLine, "fill-opacity": ["interpolate", ["linear"], ["zoom"], 14, 0.6, 16, 1] },
            });
          }
          const round = { "line-cap": "round", "line-join": "round" } as const;
          m.addLayer({ id: "minor-case", type: "line", source: "paths", filter: notIn, layout: round, paint: { "line-color": c.roadCase, "line-width": width(1.2, 9) } });
          m.addLayer({ id: "roads-case", type: "line", source: "paths", filter: cls(MINOR_ROADS), layout: round, paint: { "line-color": c.roadCase, "line-width": width(2, 16) } });
          m.addLayer({ id: "major-case", type: "line", source: "paths", filter: cls(MAJOR_ROADS), layout: round, paint: { "line-color": c.majorCase, "line-width": width(3.5, 26) } });
          m.addLayer({ id: "minor", type: "line", source: "paths", filter: notIn, layout: round, paint: { "line-color": c.road, "line-width": width(0.6, 6) } });
          m.addLayer({ id: "roads", type: "line", source: "paths", filter: cls(MINOR_ROADS), layout: round, paint: { "line-color": c.road, "line-width": width(1.2, 12) } });
          m.addLayer({ id: "major", type: "line", source: "paths", filter: cls(MAJOR_ROADS), layout: round, paint: { "line-color": c.major, "line-width": width(2.4, 21) } });
          m.addLayer({ id: "next", type: "line", source: "next", layout: round, paint: { "line-color": c.nextRoute, "line-width": width(2.5, 7), "line-opacity": 0.85 } });
          m.addLayer({ id: "route-case", type: "line", source: "route", layout: round, paint: { "line-color": c.routeCase, "line-width": width(6, 13) } });
          m.addLayer({ id: "route", type: "line", source: "route", layout: round, paint: { "line-color": c.route, "line-width": width(3.5, 8) } });

          // Place names: every place on the campus map, as HTML (no font server), thinned out by importance.
          // Every place keeps its dot at any zoom; its name shows wherever there's room for it.
          labelEls.current = geo.labels.map((l) => {
            const canteen = l.category === "canteen";
            const kind = canteen ? "canteen" : l.category === "hostel" ? "hostel" : "building";
            const node = el(
              `<span class="jm-label-dot jm-dot-${kind}"></span><span class="jm-label-text" data-side="right">${esc(shortName(l.name))}</span>`,
              `jm-label jm-label-${kind}`,
            );
            node.title = l.name;
            new maplibre.Marker({ element: node, anchor: "center" }).setLngLat([l.lng, l.lat]).addTo(m);
            return { id: l.id, rank: labelRank(l, focusVendorId), minZoom: labelMinZoom(l, focusVendorId), lngLat: [l.lng, l.lat] as [number, number], el: node, w: 0, h: 0 };
          });
          // The "© OpenStreetMap" credit starts folded into its (i) button instead of covering the map.
          m.getContainer().querySelector(".maplibregl-ctrl-attrib.maplibregl-compact-show")?.classList.remove("maplibregl-compact-show");
          setReady(true);
        });
        let raf = 0;
        m.on("move", () => {
          cancelAnimationFrame(raf);
          raf = requestAnimationFrame(() => layoutRef.current());
        });
        const markMoved = (e: { originalEvent?: unknown }) => {
          if (e.originalEvent && !userMoved.current) {
            userMoved.current = true;
            setMoved(true);
          }
        };
        m.on("dragstart", markMoved);
        m.on("zoomstart", markMoved);
        m.on("click", (e) => pickRef.current?.({ lat: e.lngLat.lat, lng: e.lngLat.lng }));
        if (pickRef.current) m.getCanvas().style.cursor = "crosshair";
        m.on("error", (e) => {
          if (STYLE_URL && !m.isStyleLoaded()) setFailed(e.error?.message ?? "Map style could not load.");
        });
        map.current = m;
      } catch (err) {
        setFailed(err instanceof Error ? err.message : "This browser can't draw the live map (WebGL is off).");
      }
    })();
    return () => {
      cancelled = true;
    };
    // theme and focusVendorId are read at creation; colours follow the theme below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [geo]);

  useEffect(
    () => () => {
      Object.values(glides.current).forEach(cancelAnimationFrame);
      map.current?.remove();
      map.current = null;
    },
    [],
  );

  // Show the names that fit: by importance and zoom, never on top of each other or of a pin.
  useEffect(() => {
    layoutRef.current = () => {
      const m = map.current;
      if (!m) return;
      const z = m.getZoom();
      const reserved: Box[] = [];
      for (const mk of Object.values(markers.current)) {
        const p = m.project(mk.getLngLat());
        const r = mk.getElement().getBoundingClientRect();
        reserved.push({ x: p.x - r.width / 2, y: p.y - r.height, w: r.width, h: r.height });
      }
      const cw = m.getContainer().clientWidth;
      const ch = m.getContainer().clientHeight;
      const items: { id: string; rank: number; box: Box; alts: Box[]; sides: Side[] }[] = [];
      // One place, one thing: where a pin (pickup canteen, drop-off) already names a place, that
      // place's own dot and name are left out; a name that repeats shows once.
      const dup = duplicateLabels(geo?.labels ?? [], [pickup && { ...pickup, vendorId: focusVendorId }, dropoff], focusVendorId);
      for (const l of labelEls.current) l.el.style.visibility = dup.has(l.id) ? "hidden" : "";
      // Every place's dot is always drawn, so no other name may cover it.
      for (const l of labelEls.current) {
        if (dup.has(l.id)) continue;
        const p = m.project(l.lngLat);
        reserved.push({ x: p.x - 5, y: p.y - 5, w: 10, h: 10, owner: l.id });
      }
      for (const l of labelEls.current) {
        // "Hide names" keeps the dots and folds every name away.
        if (!names || dup.has(l.id) || z < l.minZoom) continue;
        if (!l.w) {
          l.text = l.el.querySelector<HTMLElement>(".jm-label-text") ?? undefined;
          l.w = l.text?.offsetWidth ?? 0;
          l.h = l.text?.offsetHeight ?? 0;
        }
        if (!l.w) continue;
        const p = m.project(l.lngLat);
        // The name to the right of its dot, else left, above or below; never cut off by the map's edge.
        const { w, h } = l;
        const all: [Side, Box][] = [
          ["right", { x: p.x + 7, y: p.y - h / 2, w, h }],
          ["left", { x: p.x - 7 - w, y: p.y - h / 2, w, h }],
          ["above", { x: p.x - w / 2, y: p.y - 6 - h, w, h }],
          ["below", { x: p.x - w / 2, y: p.y + 6, w, h }],
        ];
        const ok = all.filter(([, o]) => o.x >= 2 && o.y >= 2 && o.x + o.w <= cw - 2 && o.y + o.h <= ch - 2);
        if (ok.length) items.push({ id: l.id, rank: l.rank, box: ok[0][1], alts: ok.slice(1).map(([, o]) => o), sides: ok.map(([sd]) => sd) });
      }
      const placed = placeLabels(items, reserved);
      const sidesOf = new Map(items.map((it) => [it.id, it.sides]));
      for (const l of labelEls.current) {
        const at = placed.get(l.id);
        l.el.classList.toggle("jm-collapsed", at === undefined);
        if (at !== undefined && l.text) l.text.dataset.side = sidesOf.get(l.id)![at];
      }
    };
  });
  // Lay the names out again only when something they depend on changed (moving the map does it too).
  const layoutKey = JSON.stringify([
    names,
    geo?.labels.length ?? 0,
    focusVendorId ?? "",
    [pickup?.lat, pickup?.lng, dropoff?.lat, dropoff?.lng, customer?.lat, customer?.lng],
    rider ? [rider.lat, rider.lng] : null,
    riders?.map((r) => [r.id, r.lat, r.lng]) ?? null,
  ]);
  useEffect(() => {
    layoutRef.current();
  }, [layoutKey, ready]);

  // Theme switches recolour the layers in place.
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const c = MAP_PALETTE[theme];
    const set = (layer: string, prop: string, v: unknown) => m.getLayer(layer) && m.setPaintProperty(layer, prop, v);
    if (!STYLE_URL) {
      set("bg", "background-color", c.bg);
      set("water", "fill-color", c.water);
      set("waterway", "line-color", c.water);
      set("buildings", "fill-color", ["case", ["get", "campus"], c.buildingCampus, c.building]);
      set("buildings", "fill-outline-color", c.buildingLine);
    }
    set("minor-case", "line-color", c.roadCase);
    set("roads-case", "line-color", c.roadCase);
    set("major-case", "line-color", c.majorCase);
    set("minor", "line-color", c.road);
    set("roads", "line-color", c.road);
    set("major", "line-color", c.major);
    set("next", "line-color", c.nextRoute);
    set("route-case", "line-color", c.routeCase);
    set("route", "line-color", c.route);
  }, [theme, ready]);

  // Route lines: the current leg strong, the next leg faint. Solid lines only.
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const line = (coords?: [number, number][] | null) => ({
      type: "FeatureCollection" as const,
      features: coords?.length ? [{ type: "Feature" as const, properties: {}, geometry: { type: "LineString" as const, coordinates: coords } }] : [],
    });
    (m.getSource("route") as GeoJSONSource | undefined)?.setData(line(route));
    (m.getSource("next") as GeoJSONSource | undefined)?.setData(line(nextRoute));
    m.setPaintProperty("route", "line-opacity", routeApproximate ? 0.75 : 1);
  }, [route, routeApproximate, nextRoute, ready]);

  // Fixed pins: pickup (canteen), drop-off, the customer's shared position.
  useEffect(() => {
    const m = map.current;
    if (!m || !ready || !m._ml) return;
    const ml = m._ml;
    const place = (key: string, p: LatLng | null | undefined, html: string, anchor: "bottom" | "center") => {
      const old = markers.current[key];
      if (!p) {
        old?.remove();
        delete markers.current[key];
        return;
      }
      if (old && old.getElement().dataset.html === html) {
        // The same pin at a new spot (a more precise GPS position, a moved drop-off): glide there.
        const from = old.getLngLat();
        if (from.lng === p.lng && from.lat === p.lat) return;
        cancelAnimationFrame(glides.current[key] ?? 0);
        const start = performance.now();
        const tick = (now: number) => {
          const k = Math.min(1, (now - start) / 600);
          const e = 1 - (1 - k) ** 3;
          old.setLngLat([from.lng + (p.lng - from.lng) * e, from.lat + (p.lat - from.lat) * e]);
          if (k < 1) glides.current[key] = requestAnimationFrame(tick);
        };
        glides.current[key] = requestAnimationFrame(tick);
        return;
      }
      cancelAnimationFrame(glides.current[key] ?? 0);
      old?.remove();
      const node = el(html);
      node.dataset.html = html;
      markers.current[key] = new ml.Marker({ element: node, anchor }).setLngLat([p.lng, p.lat]).addTo(m);
    };
    place("pickup", pickup, pinHtml("pickup", pickup?.name), "bottom");
    place("dropoff", dropoff, pinHtml("dropoff", dropoff?.name), "bottom");
    place("customer", customer, `<div class="jm-me">${PERSON_SMALL_SVG}</div>`, "center");
    layoutRef.current();
  }, [pickup, dropoff, customer, ready]);

  // Riders: moved smoothly between fixes, turned to their heading; removed when the server sends no position.
  const riderList = useMemo(
    () => [...(rider ? [{ ...rider, id: "rider", label: riderLabel ?? "Rider" }] : []), ...(riders ?? [])],
    [rider, riderLabel, riders],
  );
  useEffect(() => {
    const m = map.current;
    if (!m || !ready || !m._ml) return;
    const ml = m._ml;
    const keys = new Set(riderList.map((r) => `r:${r.id}`));
    for (const k of Object.keys(markers.current)) {
      if (k.startsWith("r:") && !keys.has(k)) {
        markers.current[k].remove();
        delete markers.current[k];
      }
    }
    const frames: number[] = [];
    for (const r of riderList) {
      const key = `r:${r.id}`;
      let mk = markers.current[key];
      if (!mk) {
        mk = markers.current[key] = new ml.Marker({ element: el(riderHtml(r.label), "jm-rider-wrap"), anchor: "center" }).setLngLat([r.lng, r.lat]).addTo(m);
      } else {
        const from = mk.getLngLat();
        const start = performance.now();
        const tick = (now: number) => {
          const k = Math.min(1, (now - start) / 900);
          mk.setLngLat([from.lng + (r.lng - from.lng) * k, from.lat + (r.lat - from.lat) * k]);
          if (k < 1) frames.push(requestAnimationFrame(tick));
        };
        frames.push(requestAnimationFrame(tick));
      }
      const arrow = mk.getElement().querySelector<HTMLElement>(".jm-arrow");
      if (arrow) {
        arrow.style.transform = `rotate(${r.heading ?? 0}deg)`;
        arrow.style.opacity = r.heading == null ? "0" : "1";
      }
      mk.getElement().dataset.heading = r.heading == null ? "none" : "set";
    }
    return () => frames.forEach(cancelAnimationFrame);
  }, [riderList, ready]);

  // Camera: frame the rider and where they're heading now, until the person moves the map themselves.
  const target = follow === "dropoff" ? dropoff : follow === "pickup" ? pickup : null;
  const frameKey = JSON.stringify([
    follow ?? "",
    target && [target.lat.toFixed(5), target.lng.toFixed(5)],
    follow === "all" && [pickup?.lat, dropoff?.lat, riderList.length],
    !!riderList.length,
  ]);
  const frameRef = useRef<() => void>(() => {});
  useEffect(() => {
    frameRef.current = () => {
      const m = map.current;
      if (!m || !follow) return;
      const pts = follow === "all" ? [pickup, dropoff, customer, ...riderList] : [target, ...riderList, customer];
      const b = boundsOf(pts);
      if (!b) return;
      const single = b[0][0] === b[1][0] && b[0][1] === b[1][1];
      if (single) m.easeTo({ center: b[0], zoom: 17.2, duration: 700 });
      else m.fitBounds(b, { padding: { top: 80, bottom: 60, left: 60, right: 60 }, maxZoom: 18, duration: 700 });
    };
  });
  useEffect(() => {
    if (!ready || userMoved.current) return;
    frameRef.current();
  }, [frameKey, ready]);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready || !focus) return;
    m.easeTo({ center: [focus.lng, focus.lat], zoom: Math.max(m.getZoom(), 17), duration: 600 });
  }, [focus, ready]);

  if (failed) {
    return (
      <div className={`grid place-items-center rounded-2xl bg-surface-2 p-4 text-center text-sm text-muted ${className ?? ""}`}>
        The live map can&apos;t be shown here ({failed}). Status and ETA still update above.
      </div>
    );
  }
  const c = MAP_PALETTE[theme];
  return (
    <div
      className={`jm relative overflow-hidden rounded-2xl ${className ?? ""}`}
      style={{ background: c.bg, ["--jm-label" as string]: c.label, ["--jm-halo" as string]: c.labelHalo }}
      data-theme={theme}
    >
      <div ref={box} className="h-full w-full" aria-label="Live delivery map" role="region" />
      {!geo && <p className="absolute inset-0 grid place-items-center text-sm text-muted">Loading campus map…</p>}
      {ready && !onPick && (
        <button
          type="button"
          aria-pressed={!names}
          onClick={() => {
            const next = !names;
            setNames(next);
            window.localStorage.setItem("jeats-map-names", next ? "on" : "off");
          }}
          className="absolute left-3 top-3 inline-flex items-center gap-1.5 rounded-full bg-surface/95 px-3 py-1.5 text-xs font-semibold text-text shadow-lg ring-1 ring-border"
        >
          <Tag aria-hidden className="h-3.5 w-3.5" />
          {names ? "Hide names" : "Show names"}
        </button>
      )}
      {moved && follow && (
        <button
          type="button"
          onClick={() => {
            userMoved.current = false;
            setMoved(false);
            frameRef.current();
          }}
          className="absolute bottom-3 right-3 inline-flex items-center gap-1.5 rounded-full bg-surface px-3 py-1.5 text-xs font-semibold text-text shadow-lg ring-1 ring-border"
        >
          <LocateFixed aria-hidden className="h-3.5 w-3.5" />
          Re-centre
        </button>
      )}
    </div>
  );
});
