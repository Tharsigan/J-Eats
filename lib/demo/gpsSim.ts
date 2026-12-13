/**
 * Browser demo only: simulated rider GPS.
 *
 * The browser demo has no phones sending positions, so this works out where the rider would be from
 * the demo order's own times: the rider walks from where they wait to the canteen along campus paths
 * once they accept, waits at the counter until they collect the food, then walks to the drop-off.
 * Every view it makes says `simulated: true`, and the screens label it "Simulated GPS".
 *
 * Isolation: this module only reads the demo's local data (lib/mock-db) and public/campus-geo.json.
 * It has no network calls, and the API layer only uses it when `trackingAvailable()` is false (mock
 * mode), so simulated coordinates can't reach the J Eats server or its database. The server also
 * refuses any fix marked simulated (backend/routes/tracking.py, routes/courier.py).
 */
import type { CampusGeo, TrackingView } from "../api/tracking";
import type { MockDb } from "../mock-db/db";
import type { CourierJob, Order } from "../types";
import { destinationPlace, pointAlong, riderHome, routeBetween, vendorPlace, type Route } from "./geo";

/** Walking pace, 78 m a minute: the same pace the demo job cards use. */
export const DEMO_WALK_MPS = 1.3;
/** Handing the food over at the counter. */
const HANDOVER_S = 60;

const initials = (name: string) =>
  name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("");

const at = (t: number) => new Date(t).toISOString();

/** Minutes of cooking left for a demo order (the demo has no kitchen queue). */
export function kitchenMinutesLeft(db: MockDb, order: Order, now = Date.now()): number {
  if (["ready", "out_for_delivery", "delivered", "cancelled"].includes(order.status)) return 0;
  const prep = Math.max(
    0,
    ...(order.lines ?? []).map((l) => {
      const m = db.menu.find((x) => x.id === l.itemId);
      return m ? (m.prepMinutes[0] + m.prepMinutes[1]) / 2 : 0;
    }),
  );
  if (order.status !== "preparing") return prep;
  const since = order.timeline?.filter((t) => t.status === "preparing").at(-1)?.at;
  const spent = since ? (now - new Date(since).getTime()) / 60_000 : 0;
  return Math.max(1, prep - spent);
}

const timeOf = (s: string | undefined, fallback: number) => (s ? new Date(s).getTime() : fallback);

function jobFor(db: MockDb, order: Order): CourierJob | undefined {
  return db.jobs.find((j) => j.id === order.jobId || j.orderId === order.id);
}

export type DemoTrip = {
  view: TrackingView;
  /** Minutes until the rider reaches the counter (0 when there), null without a rider. */
  riderArrivalMinutes: number | null;
  /** Minutes from the counter to the drop-off along campus paths. */
  dropoffWalkMinutes: number;
};

/** Where the demo rider is for this order right now, with the routes and ETA, as a tracking view. */
export function simulatedTrip(db: MockDb, order: Order, geo: CampusGeo, now = Date.now()): DemoTrip {
  const pickup = vendorPlace(geo, order.vendorId);
  const drop = destinationPlace(geo, order.destination, order.id);
  const leg2: Route | null = pickup ? routeBetween(geo, pickup, drop) : null;
  const leg2Minutes = leg2 ? leg2.distanceM / DEMO_WALK_MPS / 60 : 0;
  const job = jobFor(db, order);
  const rider = order.courierId ? db.users.find((u) => u.id === order.courierId) : undefined;
  const base: TrackingView = {
    orderId: order.id,
    orderStatus: order.status,
    stage: null,
    gpsState: "no_rider",
    seq: Math.floor(now / 1000),
    serverTime: at(now),
    rider: rider ? { name: rider.name, initials: initials(rider.name), vehicleMode: "walk" } : null,
    riderPosition: null,
    pickup: pickup ? { name: pickup.name, lat: pickup.lat, lng: pickup.lng } : null,
    dropoff: { name: drop.name, lat: drop.lat, lng: drop.lng },
    destinationName: order.destination ?? drop.name,
    items: (order.items ?? []).reduce((n, i) => n + i.qty, 0),
    routeAvailable: Boolean(leg2),
    nextRoute: leg2,
    simulated: true,
    flags: ["simulated", ...(drop.approximate ? ["approximate_dropoff"] : [])],
  };
  const trip = (view: Partial<TrackingView>, riderArrivalMinutes: number | null): DemoTrip => ({
    view: { ...base, ...view },
    riderArrivalMinutes,
    dropoffWalkMinutes: leg2Minutes,
  });

  if (order.status === "delivered" || order.status === "cancelled" || job?.status === "delivered") {
    return trip({ stage: "ended", gpsState: "ended", status: "ended", nextRoute: null }, null);
  }
  if (!rider || !job || !pickup || !leg2) return trip({}, null);

  const picked = job.status === "picked" || order.status === "out_for_delivery";
  if (!picked) {
    const start = riderHome(geo, rider.id);
    const leg1 = routeBetween(geo, start, pickup);
    const t0 = timeOf(job.acceptedAt, timeOf(job.createdAt ?? order.createdAt, now));
    const along = Math.max(0, ((now - t0) / 1000) * DEMO_WALK_MPS);
    const kitchenS = kitchenMinutesLeft(db, order, now) * 60;
    if (along >= leg1.distanceM) {
      const etaS = Math.max(0, kitchenS) + HANDOVER_S + leg2Minutes * 60;
      return trip({
        stage: "at_pickup", gpsState: "live", status: "active",
        riderPosition: { lat: pickup.lat, lng: pickup.lng, accuracyM: 6, heading: null, receivedAt: at(now) },
        route: { version: 1, ...leg2 }, nextRoute: null, remainingM: leg2.distanceM,
        etaAt: at(now + etaS * 1000), etaMinutes: Math.max(1, Math.ceil(etaS / 60)),
      }, 0);
    }
    const p = pointAlong(leg1, along);
    const toCounterS = p.leftM / DEMO_WALK_MPS;
    const etaS = Math.max(toCounterS, kitchenS) + HANDOVER_S + leg2Minutes * 60;
    return trip({
      stage: "to_pickup", gpsState: "live", status: "active",
      riderPosition: { ...p.at, accuracyM: 6, heading: p.heading, receivedAt: at(now) },
      route: { version: 1, ...leg1 }, remainingM: Math.round(p.leftM),
      etaAt: at(now + etaS * 1000), etaMinutes: Math.max(1, Math.ceil(etaS / 60)),
    }, toCounterS / 60);
  }

  const outAt = order.timeline?.filter((t) => t.status === "out_for_delivery").at(-1)?.at;
  const t1 = timeOf(job.pickedAt, timeOf(outAt, now));
  const along = Math.max(0, ((now - t1) / 1000) * DEMO_WALK_MPS);
  if (along >= leg2.distanceM) {
    return trip({
      stage: "at_dropoff", gpsState: "live", status: "active", pickedUpAt: at(t1),
      riderPosition: { lat: drop.lat, lng: drop.lng, accuracyM: 6, heading: null, receivedAt: at(now) },
      route: { version: 1, ...leg2 }, nextRoute: null, remainingM: 0, etaAt: at(now), etaMinutes: 0,
    }, 0);
  }
  const p = pointAlong(leg2, along);
  const etaS = p.leftM / DEMO_WALK_MPS;
  return trip({
    stage: "to_dropoff", gpsState: "live", status: "active", pickedUpAt: at(t1),
    riderPosition: { ...p.at, accuracyM: 6, heading: p.heading, receivedAt: at(now) },
    route: { version: 1, ...leg2 }, nextRoute: null, remainingM: Math.round(p.leftM),
    etaAt: at(now + etaS * 1000), etaMinutes: Math.max(1, Math.ceil(etaS / 60)),
  }, 0);
}
