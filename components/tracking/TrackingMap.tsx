"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import type { CampusGeo, LatLng } from "@/lib/api/tracking";
import { useTheme } from "next-themes";
import { useEffect, useRef, useState } from "react";
import type { GeoJSONSource, Map as MlMap, Marker } from "maplibre-gl";

/**
 * Live delivery map (MapLibre GL). By default it needs no tile server at all: it
 * draws the campus from J Eats' own OpenStreetMap-derived data (/api/campus/geo:
 * outline, paths, verified buildings), so no third party learns where riders or
 * customers are. Set NEXT_PUBLIC_MAP_STYLE_URL to a MapLibre style (for example
 * a self-hosted PMTiles style) to draw a full basemap underneath.
 *
 * This map never replaces the illustrated campus map (/customer/map).
 */
export type TrackingMapProps = {
  geo: CampusGeo | undefined;
  rider?: (LatLng & { accuracyM?: number | null; heading?: number | null }) | null;
  riderLabel?: string;
  pickup?: (LatLng & { name?: string | null }) | null;
  dropoff?: (LatLng & { name?: string | null }) | null;
  customer?: (LatLng & { accuracyM?: number | null }) | null;
  route?: [number, number][] | null;
  routeApproximate?: boolean;
  className?: string;
  /** Pick a drop-off point by tapping the map (checkout). */
  onPick?: (p: LatLng) => void;
  /** Move the view to this spot (e.g. a search result). */
  focus?: LatLng | null;
};

const STYLE_URL = process.env.NEXT_PUBLIC_MAP_STYLE_URL ?? "";

const PALETTE = {
  light: { bg: "#f4f1ea", campus: "#e9f0e2", campusLine: "#9fb38f", path: "#ffffff", pathCase: "#c9c2b3", area: "#cfe3c0", route: "#e2572b", label: "#3b3a36" },
  dark: { bg: "#14161a", campus: "#1b231d", campusLine: "#3e5a44", path: "#3a3f47", pathCase: "#22262c", area: "#21352a", route: "#ff7a45", label: "#d9d6cf" },
};

function bounds(geo: CampusGeo | undefined): [[number, number], [number, number]] | undefined {
  const pts: number[][] = [];
  const walk = (c: unknown): void => {
    if (Array.isArray(c) && typeof c[0] === "number") pts.push(c as number[]);
    else if (Array.isArray(c)) c.forEach(walk);
  };
  geo?.boundary.forEach((g) => walk((g as { coordinates?: unknown }).coordinates));
  if (!pts.length) return undefined;
  const lngs = pts.map((p) => p[0]);
  const lats = pts.map((p) => p[1]);
  return [[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]];
}

function dot(className: string, text?: string) {
  const el = document.createElement("div");
  el.className = className;
  if (text) el.textContent = text;
  return el;
}

export function TrackingMap(props: TrackingMapProps) {
  const { geo, rider, pickup, dropoff, customer, route, routeApproximate, className, onPick, riderLabel, focus } = props;
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<MlMap | null>(null);
  const markers = useRef<Record<string, Marker>>({});
  const anim = useRef<{ from: LatLng; to: LatLng; start: number } | null>(null);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState("");
  const { resolvedTheme } = useTheme();
  const theme = resolvedTheme === "dark" ? "dark" : "light";
  const pickRef = useRef(onPick);
  useEffect(() => {
    pickRef.current = onPick;
  });

  // Create the map once the campus data is here.
  useEffect(() => {
    if (!geo || !box.current || map.current) return;
    let cancelled = false;
    void (async () => {
      try {
        const maplibre = (await import("maplibre-gl")).default;
        if (cancelled || !box.current) return;
        const c = PALETTE[theme];
        const m = new maplibre.Map({
          container: box.current,
          style: STYLE_URL || { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": c.bg } }] },
          bounds: bounds(geo),
          fitBoundsOptions: { padding: 24 },
          attributionControl: { compact: true, customAttribution: geo.attribution },
          maxZoom: 19.5,
          dragRotate: false,
          pitchWithRotate: false,
        });
        m.addControl(new maplibre.NavigationControl({ showCompass: false }), "top-right");
        m.on("load", () => {
          m.addSource("campus", { type: "geojson", data: { type: "FeatureCollection", features: geo.boundary.map((g) => ({ type: "Feature", properties: {}, geometry: g })) } });
          m.addSource("areas", { type: "geojson", data: { type: "FeatureCollection", features: geo.areas.map((a) => ({ type: "Feature", properties: { name: a.name }, geometry: a.geometry })) } });
          m.addSource("paths", { type: "geojson", data: geo.paths });
          m.addSource("route", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
          if (!STYLE_URL) {
            m.addLayer({ id: "campus-fill", type: "fill", source: "campus", paint: { "fill-color": c.campus } });
          }
          m.addLayer({ id: "campus-line", type: "line", source: "campus", paint: { "line-color": c.campusLine, "line-width": 1.5, "line-dasharray": [2, 2] } });
          m.addLayer({ id: "areas", type: "fill", source: "areas", paint: { "fill-color": c.area, "fill-opacity": 0.8 } });
          m.addLayer({ id: "paths-case", type: "line", source: "paths", paint: { "line-color": c.pathCase, "line-width": ["interpolate", ["linear"], ["zoom"], 15, 3, 19, 12] }, layout: { "line-cap": "round", "line-join": "round" } });
          m.addLayer({ id: "paths", type: "line", source: "paths", paint: { "line-color": c.path, "line-width": ["interpolate", ["linear"], ["zoom"], 15, 1.5, 19, 9] }, layout: { "line-cap": "round", "line-join": "round" } });
          m.addLayer({ id: "route", type: "line", source: "route", paint: { "line-color": c.route, "line-width": ["interpolate", ["linear"], ["zoom"], 15, 3, 19, 8] }, layout: { "line-cap": "round", "line-join": "round" } });
          // Verified building names as small HTML labels (no font server needed).
          for (const l of geo.labels) {
            new maplibre.Marker({ element: dot("pointer-events-none whitespace-nowrap rounded bg-surface/70 px-1 text-[10px] font-medium text-muted", l.name) })
              .setLngLat([l.lng, l.lat])
              .addTo(m);
          }
          setReady(true);
        });
        m.on("click", (e) => pickRef.current?.({ lat: e.lngLat.lat, lng: e.lngLat.lng }));
        if (pickRef.current) m.getCanvas().style.cursor = "crosshair";
        m.on("error", (e) => {
          if (STYLE_URL && !m.isStyleLoaded()) setFailed(e.error?.message ?? "Map style could not load.");
        });
        map.current = m;
        (map.current as MlMap & { _ml?: typeof maplibre })._ml = maplibre;
      } catch (err) {
        setFailed(err instanceof Error ? err.message : "This browser can't draw the live map (WebGL is off).");
      }
    })();
    return () => {
      cancelled = true;
    };
    // theme is read once at creation; colours follow the theme below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [geo]);

  useEffect(() => () => {
    map.current?.remove();
    map.current = null;
  }, []);

  // Theme switches recolour the layers in place.
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    const c = PALETTE[theme];
    if (!STYLE_URL) {
      m.setPaintProperty("bg", "background-color", c.bg);
      m.setPaintProperty("campus-fill", "fill-color", c.campus);
    }
    m.setPaintProperty("campus-line", "line-color", c.campusLine);
    m.setPaintProperty("areas", "fill-color", c.area);
    m.setPaintProperty("paths-case", "line-color", c.pathCase);
    m.setPaintProperty("paths", "line-color", c.path);
    m.setPaintProperty("route", "line-color", c.route);
  }, [theme, ready]);

  // Route line.
  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    (m.getSource("route") as GeoJSONSource | undefined)?.setData({
      type: "FeatureCollection",
      features: route?.length ? [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: route.map(([lng, lat]) => [lng, lat]) } }] : [],
    });
    m.setPaintProperty("route", "line-dasharray", routeApproximate ? [1.5, 1.5] : [1, 0]);
  }, [route, routeApproximate, ready]);

  // Fixed markers: pickup, drop-off, the customer's shared position.
  useEffect(() => {
    const m = map.current as (MlMap & { _ml?: typeof import("maplibre-gl") }) | null;
    if (!m || !ready || !m._ml) return;
    const ml = m._ml;
    const place = (key: string, p: LatLng | null | undefined, cls: string, text: string) => {
      if (!p) {
        markers.current[key]?.remove();
        delete markers.current[key];
        return;
      }
      if (!markers.current[key]) markers.current[key] = new ml.Marker({ element: dot(cls, text) }).setLngLat([p.lng, p.lat]).addTo(m);
      else markers.current[key].setLngLat([p.lng, p.lat]);
    };
    place("pickup", pickup, "grid h-7 w-7 place-items-center rounded-full border-2 border-white bg-amber-500 text-xs font-bold text-white shadow", "🍽");
    place("dropoff", dropoff, "grid h-7 w-7 place-items-center rounded-full border-2 border-white bg-brand text-xs font-bold text-white shadow", "⌂");
    place("customer", customer, "h-4 w-4 rounded-full border-2 border-white bg-sky-500 shadow ring-4 ring-sky-500/25", "");
  }, [pickup, dropoff, customer, ready]);

  useEffect(() => {
    const m = map.current;
    if (!m || !ready || !focus) return;
    m.easeTo({ center: [focus.lng, focus.lat], zoom: Math.max(m.getZoom(), 17), duration: 600 });
  }, [focus, ready]);

  // Rider marker, moved smoothly between fixes; removed when the server sends no position.
  useEffect(() => {
    const m = map.current as (MlMap & { _ml?: typeof import("maplibre-gl") }) | null;
    if (!m || !ready || !m._ml) return;
    if (!rider) {
      markers.current.rider?.remove();
      delete markers.current.rider;
      return;
    }
    if (!markers.current.rider) {
      markers.current.rider = new m._ml.Marker({
        element: dot("grid h-9 w-9 place-items-center rounded-full border-[3px] border-white bg-neutral-900 text-[11px] font-bold text-white shadow-lg dark:bg-white dark:text-neutral-900", riderLabel ?? "R"),
      })
        .setLngLat([rider.lng, rider.lat])
        .addTo(m);
      return;
    }
    const cur = markers.current.rider.getLngLat();
    anim.current = { from: { lat: cur.lat, lng: cur.lng }, to: rider, start: performance.now() };
    let raf = 0;
    const tick = (now: number) => {
      const a = anim.current;
      if (!a || !markers.current.rider) return;
      const k = Math.min(1, (now - a.start) / 900);
      markers.current.rider.setLngLat([a.from.lng + (a.to.lng - a.from.lng) * k, a.from.lat + (a.to.lat - a.from.lat) * k]);
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [rider, riderLabel, ready]);

  if (failed) {
    return (
      <div className={`grid place-items-center rounded-2xl bg-surface-2 p-4 text-center text-sm text-muted ${className ?? ""}`}>
        The live map can&apos;t be shown here ({failed}). Status and ETA still update above.
      </div>
    );
  }
  return (
    <div className={`relative overflow-hidden rounded-2xl bg-surface-2 ${className ?? ""}`}>
      <div ref={box} className="h-full w-full" aria-label="Live delivery map" role="region" />
      {!geo && <p className="absolute inset-0 grid place-items-center text-sm text-muted">Loading campus map…</p>}
    </div>
  );
}
