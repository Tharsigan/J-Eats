/**
 * Several deliveries at once, for the rider screens. The types match backend/batching.py and
 * GET /api/courier/deliveries; the browser demo works the plan out here with the same rules
 * (pickups before drop-offs, food that's ready first, urgent drop-offs first, straight lines
 * times DETOUR_FACTOR, so the times are approximate).
 */
import type { MockDb } from "../mock-db/db";
import type { CourierJob, Order } from "../types";
import { kitchenMinutesLeft } from "./gpsSim";
import { demoGeoNow, destinationPlace, metres, riderHome, vendorPlace, type Place } from "./geo";

export const HARD_MAX_ACTIVE = 10;
export const BATCH_PICKUP_RADIUS_M = 350;
const DETOUR_FACTOR = 1.3;
const WALK_MPS = 1.3;
const COUNTER_S = 60;
const HANDOVER_S = 90;
const URGENT_SLACK_S = 5 * 60;
const TARGET_MIN = 30;

export type RouteStop = {
  seq: number;
  key: string;
  kind: "pickup" | "dropoff";
  name: string;
  vendorId?: string | null;
  lat: number | null;
  lng: number | null;
  arriveAt: string | null;
  leaveAt: string | null;
  /** Pickup: the orders collected here. */
  jobIds?: string[];
  orderIds?: string[];
  readyAt?: string | null;
  /** Drop-off: whose order (the rider's own jobs only). */
  jobId?: string;
  orderId?: string;
  dueAt?: string | null;
  late?: boolean;
};

export type DeliveryBatch = { id: string; vendorIds: string[]; pickups: string[]; jobIds: string[]; orderIds: string[] };

export type ActiveDelivery = CourierJob & {
  order?: Order;
  batchId: string | null;
  readyAt: string | null;
  dueAt: string | null;
  pickupEta: string | null;
  dropoffEta: string | null;
  stopSeq: number | null;
  late: boolean;
  /** The counter number on the bag must be typed at pickup (several bags from one counter). */
  pickupCheck: boolean;
};

export type RiderDeliveries = {
  active: number;
  capacity: number;
  remaining: number;
  deliveries: ActiveDelivery[];
  batches: DeliveryBatch[];
  route: RouteStop[];
  routeApproximate: boolean;
  routeChanged: boolean;
  serverTime: string;
};

export function capacityOf(setting: number | undefined): number {
  return Math.max(1, Math.min(HARD_MAX_ACTIVE, Math.round(setting ?? 1)));
}

type Stop = {
  key: string;
  kind: "pickup" | "dropoff";
  name: string;
  vendorId?: string;
  point: Place | null;
  jobIds: string[];
  orderIds: string[];
  readyAt: number;
  due: number;
  picked: boolean;
  jobId?: string;
  orderId?: string;
};

const travel = (a: Place | null, b: Place | null) => (a && b ? (metres(a, b) * DETOUR_FACTOR) / WALK_MPS : 0);
const iso = (t: number | null | undefined) => (t == null ? null : new Date(t).toISOString());

/** The demo rider's live deliveries with the recommended order of stops. */
export function demoDeliveries(db: MockDb, riderId: string, now = Date.now()): RiderDeliveries {
  const geo = demoGeoNow();
  const capacity = capacityOf(db.settings.maxActiveJobsPerRider);
  const jobs = db.jobs.filter((j) => j.courierId === riderId && (j.status === "accepted" || j.status === "picked"));
  const stops = new Map<string, Stop>();
  const info = new Map<string, { ready: number; due: number }>();
  for (const j of jobs) {
    const o = db.orders.find((x) => x.id === j.orderId);
    const ready = o ? now + kitchenMinutesLeft(db, o, now) * 60_000 : now;
    const due = new Date(o?.createdAt ?? o?.placedAt ?? now).getTime() + TARGET_MIN * 60_000;
    info.set(j.id, { ready, due });
    const vendorId = o?.vendorId ?? "";
    if (j.status === "accepted") {
      const key = `pickup:${vendorId}`;
      const st = stops.get(key) ?? {
        key, kind: "pickup", name: j.from, vendorId, point: geo ? vendorPlace(geo, vendorId) : null,
        jobIds: [], orderIds: [], readyAt: ready, due: Infinity, picked: false,
      };
      st.jobIds.push(j.id);
      if (j.orderId) st.orderIds.push(j.orderId);
      st.readyAt = Math.max(st.readyAt, ready);
      stops.set(key, st);
    }
    stops.set(`drop:${j.id}`, {
      key: `drop:${j.id}`, kind: "dropoff", name: j.to, vendorId,
      point: geo ? destinationPlace(geo, o?.destination ?? j.to, j.orderId ?? j.id) : null,
      jobIds: [j.id], orderIds: j.orderId ? [j.orderId] : [], readyAt: ready, due, picked: j.status === "picked",
      jobId: j.id, orderId: j.orderId,
    });
  }
  // Greedy plan, the same rules as backend/batching.py _greedy.
  const left = new Map(stops);
  const collected = new Set([...stops.values()].filter((s) => s.kind === "dropoff" && s.picked).map((s) => s.key));
  let t = now;
  let pos: Place | null = geo ? riderHome(geo, riderId) : null;
  const route: RouteStop[] = [];
  while (left.size) {
    let best: Stop | null = null;
    let bestScore = Infinity;
    for (const s of left.values()) {
      if (s.kind === "dropoff" && !collected.has(s.key)) continue;
      const arrive = t + travel(pos, s.point) * 1000;
      let score: number;
      if (s.kind === "pickup") score = Math.max(arrive, s.readyAt) + COUNTER_S * 1000 - t;
      else {
        score = arrive + HANDOVER_S * 1000 - t;
        if (s.due - arrive < URGENT_SLACK_S * 1000) score -= 3_600_000;
      }
      if (score < bestScore || (score === bestScore && best && s.key < best.key)) {
        best = s;
        bestScore = score;
      }
    }
    if (!best) break;
    left.delete(best.key);
    const arrive = t + travel(pos, best.point) * 1000;
    const leave = best.kind === "pickup" ? Math.max(arrive, best.readyAt) + COUNTER_S * 1000 : arrive + HANDOVER_S * 1000;
    if (best.kind === "pickup") best.jobIds.forEach((id) => collected.add(`drop:${id}`));
    route.push({
      seq: route.length + 1, key: best.key, kind: best.kind, name: best.name, vendorId: best.vendorId ?? null,
      lat: best.point?.lat ?? null, lng: best.point?.lng ?? null, arriveAt: iso(arrive), leaveAt: iso(leave),
      ...(best.kind === "pickup"
        ? { jobIds: best.jobIds, orderIds: best.orderIds, readyAt: iso(best.readyAt) }
        : { jobId: best.jobId, orderId: best.orderId, dueAt: iso(best.due), late: arrive > best.due }),
    });
    t = leave;
    pos = best.point ?? pos;
  }
  // Batches: one per canteen, nearby canteens together.
  const batches: (DeliveryBatch & { points: (Place | null)[] })[] = [];
  for (const j of jobs) {
    const o = db.orders.find((x) => x.id === j.orderId);
    const v = o?.vendorId ?? "";
    const p = geo ? vendorPlace(geo, v) : null;
    let home = batches.find((b) => b.vendorIds.includes(v) || (p && b.points.some((q) => q && metres(p, q) <= BATCH_PICKUP_RADIUS_M)));
    if (!home) {
      home = { id: `b_${j.id}`, vendorIds: [], pickups: [], jobIds: [], orderIds: [], points: [] };
      batches.push(home);
    }
    if (!home.vendorIds.includes(v)) {
      home.vendorIds.push(v);
      home.pickups.push(j.from);
      home.points.push(p);
    }
    home.jobIds.push(j.id);
    if (j.orderId) home.orderIds.push(j.orderId);
  }
  const deliveries: ActiveDelivery[] = jobs.map((j) => {
    const o = db.orders.find((x) => x.id === j.orderId);
    const drop = route.find((s) => s.kind === "dropoff" && s.jobId === j.id);
    const pick = route.find((s) => s.kind === "pickup" && s.jobIds?.includes(j.id));
    const sameCounter = jobs.filter((x) => x.status === "accepted" && db.orders.find((y) => y.id === x.orderId)?.vendorId === o?.vendorId).length;
    return {
      ...j,
      order: o,
      batchId: batches.find((b) => b.jobIds.includes(j.id))?.id ?? null,
      readyAt: iso(info.get(j.id)?.ready),
      dueAt: iso(info.get(j.id)?.due),
      pickupEta: pick?.arriveAt ?? null,
      dropoffEta: drop?.arriveAt ?? null,
      stopSeq: drop?.seq ?? null,
      late: Boolean(drop?.late),
      pickupCheck: j.status === "accepted" && sameCounter > 1,
    };
  });
  deliveries.sort((a, b) => (a.stopSeq ?? 99) - (b.stopSeq ?? 99));
  return {
    active: jobs.length,
    capacity,
    remaining: Math.max(0, capacity - jobs.length),
    deliveries,
    batches: batches.map((b) => ({ id: b.id, vendorIds: b.vendorIds, pickups: b.pickups, jobIds: b.jobIds, orderIds: b.orderIds })),
    route,
    routeApproximate: true,
    routeChanged: false,
    serverTime: new Date(now).toISOString(),
  };
}

/** Does a job at `vendorId` fit with what the rider holds? (demo: the same or a nearby canteen, nothing collected yet) */
export function demoFits(db: MockDb, riderId: string, vendorId: string | undefined): boolean {
  const held = db.jobs.filter((j) => j.courierId === riderId && (j.status === "accepted" || j.status === "picked"));
  if (!held.length) return true;
  if (held.some((j) => j.status === "picked")) return false;
  const geo = demoGeoNow();
  const p = geo ? vendorPlace(geo, vendorId) : null;
  return held.some((j) => {
    const v = db.orders.find((o) => o.id === j.orderId)?.vendorId;
    if (v === vendorId) return true;
    const q = geo ? vendorPlace(geo, v) : null;
    return Boolean(p && q && metres(p, q) <= BATCH_PICKUP_RADIUS_M);
  });
}
