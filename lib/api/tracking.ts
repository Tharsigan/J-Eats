/**
 * Live delivery tracking, drop-off points, rider contact and order chat.
 *
 * With the real Flask API these calls show only real GPS fixes. In the full browser
 * demo (mock mode) `simulatedGps()` is true instead: the tracking reads return a
 * simulated rider (lib/demo/gpsSim.ts) marked `simulated: true` and labelled
 * "Simulated GPS" on screen; nothing simulated is ever sent to the server.
 * Turn it on with NEXT_PUBLIC_USE_MOCKS=false, or NEXT_PUBLIC_LIVE_FEATURES=...,tracking
 * (together with orders and courier, which tracking follows).
 */
import type { FeatureCollection, Geometry } from "geojson";

import { ApiError, apiFetch, apiFetchOptional, isLive, requireSession } from "./client";
import { loadDemoGeo } from "../demo/geo";
import { simulatedTrip } from "../demo/gpsSim";
import { readDb } from "../mock-db/db";

export function trackingAvailable() {
  return isLive("tracking");
}

/**
 * True only in the full browser demo (orders, riders and tracking all on demo data): the screens then
 * follow a simulated rider (lib/demo/gpsSim.ts), labelled "Simulated GPS". Never with the real API,
 * so simulated positions can't mix with real orders.
 */
export function simulatedGps() {
  return !isLive("tracking") && !isLive("orders") && !isLive("courier");
}

/** Tracking available at all: real GPS through the API, or the demo's simulated GPS. */
export function liveMapAvailable() {
  return trackingAvailable() || simulatedGps();
}

async function demoView(orderId: string, allowed: (o: { customerId?: string; courierId?: string; vendorId?: string }, role: string, userId: string) => boolean) {
  const geo = await loadDemoGeo();
  const session = requireSession();
  const db = readDb();
  const order = db.orders.find((o) => o.id === orderId);
  if (!order || !(session.role === "admin" || allowed(order, session.role, session.userId))) throw new ApiError(404, "Order not found.");
  if (!geo) return undefined;
  return simulatedTrip(db, order, geo).view;
}

export type LatLng = { lat: number; lng: number };

export type CampusGeoPlace = {
  id: string;
  name: string;
  kind: "cafeteria" | "pickup";
  placeKey?: string | null;
  vendorId?: string | null;
  isDropoff: boolean;
  lat: number | null;
  lng: number | null;
  entrance: LatLng | null;
  geofenceM: number;
  verified: boolean;
  source?: string | null;
};

export type CampusGeo = {
  boundary: Geometry[];
  restricted: Geometry[];
  gates: ({ name?: string } & LatLng)[];
  locations: CampusGeoPlace[];
  /** Every place on the university's campus map (source: matched in OpenStreetMap, or its spot on the campus map). */
  labels: ({ id: string; name: string; category: string; vendorId?: string | null; source?: "osm" | "campus_map" } & LatLng)[];
  areas: { id: string; name: string; geometry: Geometry }[];
  dropoffs: CampusGeoPlace[];
  paths: FeatureCollection;
  unverifiedPlaces: string[];
  attribution: string;
};

export type GpsState = "live" | "delayed" | "lost" | "paused" | "approaching_campus" | "not_started" | "no_rider" | "ended";
export type Stage = "to_pickup" | "at_pickup" | "to_dropoff" | "at_dropoff" | "ended" | null;

export type TrackingView = {
  orderId: string;
  orderStatus: string;
  stage: Stage;
  gpsState: GpsState;
  seq: number;
  sessionId?: string | null;
  assignmentNo?: number | null;
  rider: { name: string; initials: string; vehicleMode?: string | null } | null;
  riderPosition: (LatLng & { accuracyM?: number | null; heading?: number | null; receivedAt?: string | null }) | null;
  lastSeenNear?: string | null;
  pickup: { name: string; lat: number | null; lng: number | null } | null;
  dropoff?: { name: string | null; lat: number | null; lng: number | null; note?: string | null };
  route?: { version: number; coordinates: [number, number][]; distanceM: number; approximate: boolean } | null;
  routeAvailable?: boolean;
  /** Before pickup: the canteen-to-customer leg, drawn faint so the whole trip shows. */
  nextRoute?: { coordinates: [number, number][]; distanceM: number; approximate: boolean } | null;
  remainingM?: number | null;
  etaAt?: string | null;
  etaMinutes?: number;
  serverTime: string;
  canCall?: boolean;
  myLocationShare?: { until: string | null };
  customerShared?: (LatLng & { accuracyM?: number | null; until: string }) | null;
  settings?: { intervalMovingS: number; intervalIdleS: number; consentVersion: string };
  status?: "active" | "paused" | "ended" | null;
  flags?: string[];
  destinationName?: string | null;
  items?: number;
  pickedUpAt?: string | null;
  /** Browser demo only: the rider position is simulated (lib/demo/gpsSim.ts), never a real GPS fix. */
  simulated?: boolean;
  /**
   * The rider carries other orders too (backend/batching.py): how many stops come before this one.
   * Never anything about the other customers. While the rider is at another customer's door first,
   * riderPosition and route are null.
   */
  batch?: { stopsBefore: number; deliveriesBefore: number; nextIsYours: boolean; approximate: boolean; arriveAt: string | null } | null;
};

export type Fix = { lat: number; lng: number; accuracy: number; t: number; heading?: number | null; speed?: number | null };

export type ChatMessage = {
  id: number;
  orderId: string;
  senderRole: "customer" | "courier" | "system";
  kind: "text" | "quick" | "system";
  body: string | null;
  mine: boolean;
  clientId?: string | null;
  createdAt: string;
};

export type Conversation = {
  messages: ChatMessage[];
  otherLastReadId: number;
  myLastReadId: number;
  unread: number;
  open: boolean;
  quickReplies: string[];
};

const asJson = (b: unknown) => JSON.stringify(b);

// ------------------------------------------------------------------ campus
/**
 * The campus outline, paths and verified places. Without the J Eats server (the browser
 * demo) this reads public/campus-geo.json: the same OpenStreetMap-derived campus, exported
 * from backend/data by `python campus_geo.py --export-public`. It holds geography only,
 * never a rider or customer position.
 */
const staticGeo = async (): Promise<CampusGeo> => {
  const res = await fetch("/campus-geo.json");
  if (!res.ok) throw new Error("The campus map could not load.");
  return (await res.json()) as CampusGeo;
};

const loadCampusGeo = async (live: boolean): Promise<CampusGeo> => {
  if (!live) return staticGeo();
  const [api, local] = await Promise.all([apiFetch<CampusGeo>("/campus/geo"), staticGeo().catch(() => null)]);
  return { ...api, labels: mergeLabels(api.labels, local?.labels) };
};

/**
 * The campus map data, shared by every map on the page: one request for all of them, reused for a
 * minute, so a map opening next to another (or a demo refresh) is drawn at once with the same data
 * instead of fetching it again and redrawing. A failed load is not kept.
 */
const GEO_REUSE_MS = 60_000;
let geoCache: { live: boolean; at: number; p: Promise<CampusGeo> } | null = null;
export const getCampusGeo = (): Promise<CampusGeo> => {
  const live = trackingAvailable();
  if (geoCache && geoCache.live === live && Date.now() - geoCache.at < GEO_REUSE_MS) return geoCache.p;
  const p = loadCampusGeo(live);
  const entry = { live, at: Date.now(), p };
  geoCache = entry;
  p.catch(() => {
    if (geoCache === entry) geoCache = null;
  });
  return p;
};

/**
 * Every place name, even when the API server is older than this page: the server's labels win, and any
 * place it doesn't send is taken from the campus map shipped with the site (public/campus-geo.json).
 */
export function mergeLabels(api: CampusGeo["labels"] | undefined, local: CampusGeo["labels"] | undefined): CampusGeo["labels"] {
  const out = [...(api ?? [])];
  const seen = new Set(out.map((l) => l.id));
  const byName = new Map(out.map((l) => [l.name.toLowerCase(), l]));
  for (const l of local ?? []) {
    const twin = byName.get(l.name.toLowerCase());
    if (twin && !twin.vendorId && l.vendorId) twin.vendorId = l.vendorId;
    if (seen.has(l.id) || twin) continue;
    out.push(l);
  }
  return out;
}

/**
 * Building outlines and water around campus (OpenStreetMap via Overture), drawn under the roads so the
 * live map reads like a street map. A static file built by tools/campus-geo/build_basemap.py: no tile
 * server, and nothing about riders or customers. Fetched once per page load.
 */
let basemap: Promise<FeatureCollection> | null = null;
export function getCampusBasemap(): Promise<FeatureCollection> {
  basemap ??= fetch("/campus-basemap.json")
    .then((r) => (r.ok ? (r.json() as Promise<FeatureCollection>) : { type: "FeatureCollection" as const, features: [] }))
    .catch(() => ({ type: "FeatureCollection" as const, features: [] }));
  return basemap;
}

/** The canteen's point: the one set in the database, else its spot on the university's campus map. */
export function vendorMapPoint(geo: CampusGeo | undefined, vendorId: string | undefined) {
  const verified = vendorPickupPoint(geo, vendorId);
  if (verified) return verified;
  const l = geo?.labels.find((x) => x.category === "canteen" && x.vendorId && x.vendorId === vendorId);
  return l ? { lat: l.lat, lng: l.lng, name: l.name } : null;
}

/** The canteen's verified pickup point on the campus map, or null when it has none yet. */
export function vendorPickupPoint(geo: CampusGeo | undefined, vendorId: string | undefined) {
  const loc = geo?.locations.find((l) => l.vendorId && l.vendorId === vendorId && l.verified && l.entrance);
  return loc?.entrance ? { ...loc.entrance, name: loc.name } : null;
}
export const listDropoffs = () => apiFetch<CampusGeoPlace[]>("/campus/dropoffs");
/** Where the rider will go for a pin or a named point (server-checked; pins move onto the nearest path). */
export type ResolvedDropoff = { kind: "dropoff" | "pin"; locationId: string | null; name: string; lat: number; lng: number; movedM?: number };
export const resolveDropoff = (p: (LatLng & { place?: boolean }) | { dropLocationId: string }) => apiFetch<ResolvedDropoff>("/campus/dropoff/resolve", { method: "POST", body: asJson(p) });

// ------------------------------------------------------------------ rider
export const getRiderTracking = async (jobId: string): Promise<TrackingView | undefined> => {
  if (simulatedGps()) {
    const job = readDb().jobs.find((j) => j.id === jobId);
    if (!job?.orderId) return undefined;
    return demoView(job.orderId, (o, role, uid) => role === "courier" && o.courierId === uid);
  }
  return apiFetchOptional<TrackingView>(`/courier/jobs/${jobId}/tracking`);
};
export const startTracking = (jobId: string, consentVersion: string, vehicleMode?: string) =>
  apiFetch<TrackingView>(`/courier/jobs/${jobId}/tracking/start`, { method: "POST", body: asJson({ consentVersion, vehicleMode }) });
export const setTrackingState = (jobId: string, state: "active" | "paused" | "stopped") =>
  apiFetch<TrackingView>(`/courier/jobs/${jobId}/tracking`, { method: "PATCH", body: asJson({ state }) });
export const sendFixes = (jobId: string, fixes: Fix[]) =>
  apiFetch<{ accepted: number; ignored: number; gpsState: GpsState; stage: Stage }>(
    `/courier/jobs/${jobId}/tracking/locations`,
    { method: "POST", body: asJson({ fixes }) },
    { quiet: true },
  );
export const markArrived = (jobId: string, near?: { lat: number; lng: number; accuracy: number }) =>
  apiFetch<TrackingView>(`/courier/jobs/${jobId}/tracking/arrived`, { method: "POST", body: asJson(near ?? {}) });
export const releaseJob = (jobId: string) => apiFetch<{ ok: true }>(`/courier/jobs/${jobId}/release`, { method: "POST" });

// ------------------------------------------------------------------ customer
export const getOrderTracking = async (orderId: string): Promise<TrackingView | undefined> => {
  if (simulatedGps()) return demoView(orderId, (o, role, uid) => role === "customer" && o.customerId === uid);
  return apiFetchOptional<TrackingView>(`/orders/${orderId}/tracking`);
};
export const getRiderContact = (orderId: string) =>
  apiFetch<{ name: string; phone: string; tel: string }>(`/orders/${orderId}/rider-contact`);
export const shareMyLocation = (orderId: string, p: { lat: number; lng: number; accuracy: number; minutes: 5 | 15 | 30 }) =>
  apiFetch<TrackingView>(`/orders/${orderId}/my-location`, { method: "PUT", body: asJson(p) }, { quiet: true });
export const stopMyLocation = (orderId: string) =>
  apiFetch<{ ok: true }>(`/orders/${orderId}/my-location`, { method: "DELETE" }, { quiet: true });
export type DropChoice = { dropLocationId?: string; dropPin?: LatLng & { place?: boolean }; dropNote?: string; destination?: string };
export const changeDropoff = (orderId: string, choice: DropChoice) =>
  apiFetch<TrackingView>(`/orders/${orderId}/dropoff`, { method: "PUT", body: asJson(choice) });

// ------------------------------------------------------------------ cafeteria
export const ridersApproaching = async (): Promise<TrackingView[]> => {
  if (simulatedGps()) {
    const geo = await loadDemoGeo();
    const session = requireSession();
    const db = readDb();
    const vendorId = db.users.find((u) => u.id === session.userId)?.vendorId;
    if (!geo || !vendorId) return [];
    return db.orders
      .filter((o) => o.vendorId === vendorId && o.courierId && o.fulfillment === "delivery" && ["accepted", "preparing", "ready"].includes(o.status))
      .map((o) => simulatedTrip(db, o, geo).view)
      .filter((v) => v.stage === "to_pickup" || v.stage === "at_pickup")
      // Like the API: a canteen sees the rider coming to its counter, never where the food goes.
      .map((v) => ({ ...v, dropoff: undefined, nextRoute: null, destinationName: null }));
  }
  return apiFetch<TrackingView[]>("/cafeteria/riders/approaching");
};

// ------------------------------------------------------------------ chat
export const getMessages = (orderId: string, after = 0) =>
  apiFetchOptional<Conversation>(`/orders/${orderId}/messages${after ? `?after=${after}` : ""}`);
export const sendMessage = (orderId: string, body: string, clientId: string, kind: "text" | "quick" = "text") =>
  apiFetch<ChatMessage>(`/orders/${orderId}/messages`, { method: "POST", body: asJson({ body, clientId, kind }) }, { quiet: true });
export const markMessagesRead = (orderId: string, lastReadId: number) =>
  apiFetch<{ myLastReadId: number }>(`/orders/${orderId}/messages/read`, { method: "POST", body: asJson({ lastReadId }) }, { quiet: true });
export const reportMessage = (orderId: string, messageId: number) =>
  apiFetch<{ ok: true }>(`/orders/${orderId}/messages/${messageId}/report`, { method: "POST" }, { quiet: true });

// ------------------------------------------------------------------ live stream
export const liveTicket = (orderIds: string[]) =>
  apiFetch<{ ticket: string; expiresIn: number; orderIds: string[] }>("/live/ticket", { method: "POST", body: asJson({ orderIds }) }, { quiet: true });

/**
 * Job distance for job cards. Against the real API distanceM is the length along campus
 * paths when both ends have verified coordinates, and 0 when it isn't known (never made up).
 * The browser demo's numbers are schematic and say so.
 */
export function jobDistanceText(distanceM: number, live: boolean) {
  if (!live) return `${(distanceM / 1000).toFixed(1)} km schematic distance · ${Math.max(6, Math.round(distanceM / 70))} min walking estimate`;
  if (!distanceM) return "Distance not known yet (no verified map position)";
  return `${(distanceM / 1000).toFixed(1)} km along campus paths · about ${Math.max(2, Math.round(distanceM / 78))} min walking`;
}
