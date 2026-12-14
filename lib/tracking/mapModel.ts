/**
 * Pure logic behind the live tracking map (components/tracking/TrackingMap.tsx), kept free of
 * MapLibre and React so it can be unit-tested: colours, which place names show at which zoom,
 * label collisions, and the trip steps every role sees.
 */

export type MapTheme = "light" | "dark";

/** A street-map palette in the spirit of ride-hailing apps: neutral land, white or slate roads, no tinted campus. */
export const MAP_PALETTE = {
  light: {
    bg: "#f3f3f1",
    building: "#e3e3df",
    buildingCampus: "#dcdcd7",
    buildingLine: "#d0d0ca",
    water: "#c5dbee",
    roadCase: "#dcdcd6",
    road: "#ffffff",
    majorCase: "#cfcfc8",
    major: "#ffffff",
    route: "#111111",
    routeCase: "#ffffff",
    nextRoute: "#9a9a96",
    label: "#3d3d3a",
    labelHalo: "rgba(243,243,241,0.92)",
  },
  dark: {
    bg: "#0c0d0f",
    building: "#17191c",
    buildingCampus: "#1b1e22",
    buildingLine: "#22262b",
    water: "#0f1c29",
    roadCase: "#0c0d0f",
    road: "#2a2e34",
    majorCase: "#0c0d0f",
    major: "#3a3f46",
    route: "#f4f4f2",
    routeCase: "#0c0d0f",
    nextRoute: "#5d636b",
    label: "#a7acb3",
    labelHalo: "rgba(12,13,15,0.85)",
  },
} as const satisfies Record<MapTheme, Record<string, string>>;

/** Road classes in campus_paths.geojson, from widest to narrowest. */
export const MAJOR_ROADS = ["trunk", "primary", "secondary"];
export const MINOR_ROADS = ["tertiary", "residential", "living_street", "unclassified", "unknown"];

export type MapLabel = {
  id: string;
  name: string;
  category: string;
  lat: number;
  lng: number;
  vendorId?: string | null;
  approximate?: boolean;
};

/** Small sports places crowd the map: they appear only when zoomed in close. */
const SMALL = /court|pool|ground/i;

/** Lower number = more important. Canteens first, the trip's canteen above all. */
export function labelRank(l: MapLabel, focusVendorId?: string | null): number {
  if (focusVendorId && l.vendorId === focusVendorId) return 0;
  if (l.category === "canteen") return 1;
  if (l.category === "hostel") return 3;
  if (SMALL.test(l.name)) return 4;
  return 2;
}

/** The zoom from which a place's NAME may show (its dot always shows). */
export function labelMinZoom(l: MapLabel, focusVendorId?: string | null): number {
  const rank = labelRank(l, focusVendorId);
  return [0, 0, 0, 15, 16][rank];
}

/** A shorter name for the map, as people say it ("Faculty of Management Studies and Commerce" -> "FMSC"). */
export function shortName(name: string): string {
  const known: Record<string, string> = {
    "Faculty of Management Studies and Commerce": "FMSC",
    "Sri Jayewardenepura Campus Ground": "Campus Ground",
    "Bandaranayake Hall (BASHA)": "BASHA Hall",
    "Faculty of Graduate Studies": "Graduate Studies",
    "Department of Chemistry": "Chemistry",
    "Department of Zoology": "Zoology",
    "Department of Botany": "Botany",
  };
  const near = /^Near (.+)$/.exec(name);
  if (near && known[near[1]]) return `Near ${known[near[1]]}`;
  return known[name] ?? name;
}

/** Metres between two points (small distances on campus: an equirectangular approximation is enough). */
export function metresBetween(a: { lat: number; lng: number }, b: { lat: number; lng: number }): number {
  const k = Math.PI / 180;
  const x = (b.lng - a.lng) * k * Math.cos(((a.lat + b.lat) / 2) * k);
  const y = (b.lat - a.lat) * k;
  return Math.sqrt(x * x + y * y) * 6_371_000;
}

const norm = (s?: string | null) => shortName(s ?? "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

export type PinPlace = { lat: number; lng: number; name?: string | null; vendorId?: string | null };

/**
 * One place, one thing on the map. A place that already has a pin (the pickup canteen, the
 * drop-off) shows only the pin with its name, not a second name label on top; and when two
 * labels name the same place, only the more important one stays. Returns the label ids to leave out.
 */
export function duplicateLabels(labels: MapLabel[], pins: (PinPlace | null | undefined)[], focusVendorId?: string | null, nearM = 35): Set<string> {
  const out = new Set<string>();
  const placed = pins.filter((p): p is PinPlace => !!p && Number.isFinite(p.lat) && Number.isFinite(p.lng));
  for (const l of labels) {
    for (const p of placed) {
      const sameVendor = !!p.vendorId && p.vendorId === l.vendorId;
      const sameName = !!p.name && norm(p.name) === norm(l.name);
      if (sameVendor || sameName || metresBetween(l, p) <= nearM) {
        out.add(l.id);
        break;
      }
    }
  }
  const seen = new Map<string, MapLabel>();
  for (const l of [...labels].sort((a, b) => labelRank(a, focusVendorId) - labelRank(b, focusVendorId))) {
    const k = norm(l.name);
    const first = seen.get(k);
    if (first && metresBetween(first, l) < 300) out.add(l.id);
    else if (!first) seen.set(k, l);
  }
  return out;
}

export type Box = { x: number; y: number; w: number; h: number; /** whose dot this is (never blocks its own name) */ owner?: string };

/**
 * Which labels to show: by importance, a label is kept only if its box doesn't overlap one
 * already kept (and any reserved box, such as a pin or another place's dot). A label may offer
 * alternative boxes (e.g. the name on the left of its dot); the first that fits is used.
 * Returns id -> index of the box used (0 = `box`, 1.. = `alts`).
 */
export function placeLabels<T extends { id: string; rank: number; box: Box; alts?: Box[] }>(items: T[], reserved: Box[] = [], gap = 3): Map<string, number> {
  const kept: Box[] = [...reserved];
  const out = new Map<string, number>();
  const hit = (a: Box, b: Box) => a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.h + gap && b.y < a.y + a.h + gap;
  for (const it of [...items].sort((a, b) => a.rank - b.rank)) {
    const options = [it.box, ...(it.alts ?? [])];
    const i = options.findIndex((o) => !kept.some((k) => k.owner !== it.id && hit(k, o)));
    if (i < 0) continue;
    kept.push(options[i]);
    out.set(it.id, i);
  }
  return out;
}

/** placeLabels() when only whether a label shows matters. */
export function cullLabels<T extends { id: string; rank: number; box: Box; alts?: Box[] }>(items: T[], reserved: Box[] = [], gap = 3): Set<string> {
  return new Set(placeLabels(items, reserved, gap).keys());
}

// ------------------------------------------------------------------ the trip, step by step
export type TripStage = "to_pickup" | "at_pickup" | "to_dropoff" | "at_dropoff" | "ended" | null | undefined;

export type TripInput = {
  orderStatus: string;
  stage: TripStage;
  hasRider: boolean;
  pickedUp?: boolean;
};

export type TripStep = { key: string; label: string; state: "done" | "now" | "next" };

/**
 * The steps along the top of the live map, the same for customer and rider:
 * kitchen -> rider heading to the canteen -> picked up -> arriving.
 */
export function tripSteps(t: TripInput): TripStep[] {
  const delivered = t.orderStatus === "delivered";
  const picked = delivered || !!t.pickedUp || t.orderStatus === "out_for_delivery" || t.stage === "to_dropoff" || t.stage === "at_dropoff";
  const ready = picked || t.orderStatus === "ready";
  const atCounter = picked || t.stage === "at_pickup";
  const arrived = delivered || t.stage === "at_dropoff";
  const order: [string, string, boolean][] = [
    ["kitchen", ready ? "Food ready" : "Preparing", ready],
    ["rider", !t.hasRider ? "Finding a rider" : atCounter ? "Rider at the canteen" : "Rider to the canteen", atCounter],
    ["picked", "Picked up", picked],
    ["arriving", delivered ? "Delivered" : arrived ? "Rider has arrived" : "On the way to you", delivered],
  ];
  const firstOpen = order.findIndex(([, , done]) => !done);
  return order.map(([key, label, done], i) => ({ key, label, state: done ? "done" : i === firstOpen ? "now" : "next" }));
}

/** What the camera should frame: the rider and the place they are heading to now. */
export function legTarget(stage: TripStage, pickedUp: boolean): "pickup" | "dropoff" {
  if (pickedUp || stage === "to_dropoff" || stage === "at_dropoff" || stage === "ended") return "dropoff";
  return "pickup";
}

/** [[west, south], [east, north]] around the given points, or null for none. */
export function boundsOf(points: ({ lat: number; lng: number } | null | undefined)[]): [[number, number], [number, number]] | null {
  const ps = points.filter((p): p is { lat: number; lng: number } => !!p && Number.isFinite(p.lat) && Number.isFinite(p.lng));
  if (!ps.length) return null;
  const lngs = ps.map((p) => p.lng);
  const lats = ps.map((p) => p.lat);
  return [
    [Math.min(...lngs), Math.min(...lats)],
    [Math.max(...lngs), Math.max(...lats)],
  ];
}
