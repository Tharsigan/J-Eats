/**
 * Browser demo only: automatic rider assignment, the same rules as backend/dispatch.py on the demo's
 * own data. A new delivery job is offered to the nearest eligible rider (approved, online, not on a
 * delivery at capacity, holding only food from the same or a nearby canteen, not already offered or declined, no other live offer, within the radius) for
 * `offerSeconds`; a decline, an expiry or going offline passes it on; after `maxOffers` offers, or
 * with nobody eligible, it goes to the open board. Riders' positions are the simulated ones
 * (lib/demo/gpsSim.ts): where each demo rider waits on campus.
 */
import type { CampusGeo } from "../api/tracking";
import type { MockDb } from "../mock-db/db";
import { notify } from "../mock-db/events";
import type { CourierJob } from "../types";
import { formatRs } from "../utils";
import { demoGeoNow, riderHome, routeBetween, vendorPlace } from "./geo";
import { capacityOf, demoFits } from "./batching";

export const DEMO_DISPATCH = { enabled: true, offerSeconds: 60, maxOffers: 3, radiusM: 3000, presenceFreshSeconds: 120 };
const ACTIVE: CourierJob["status"][] = ["accepted", "picked"];

export const dispatchCfg = (db: MockDb) => ({ ...DEMO_DISPATCH, ...(db.dispatch ?? {}) });

export type DemoCandidate = {
  courierId: string;
  name: string;
  activeJobs: number;
  distanceM: number | null;
  alongPaths: boolean;
  locationAt: string | null;
  eligible: boolean;
  reason: string | null;
};

const liveOffer = (j: CourierJob, now: number) =>
  j.status === "open" && !!j.offeredTo && !!j.offerExpiresAt && new Date(j.offerExpiresAt).getTime() > now;

/** Every approved rider for this job, nearest first, with why one can't get an automatic offer now. */
export function demoCandidates(db: MockDb, job: CourierJob, geo: CampusGeo | null = demoGeoNow(), now = Date.now(), forOffer = true): DemoCandidate[] {
  const order = db.orders.find((o) => o.id === job.orderId);
  const pickup = geo ? vendorPlace(geo, order?.vendorId) : null;
  const riders = db.users.filter((u) => u.role === "courier" && u.verificationStatus === "approved");
  const out = riders.map((r): DemoCandidate => {
    const activeJobs = db.jobs.filter((j) => j.courierId === r.id && ACTIVE.includes(j.status)).length;
    const online = db.riderOnline[r.id] ?? true;
    const home = geo && online ? riderHome(geo, r.id) : null;
    const route = home && pickup && geo ? routeBetween(geo, home, pickup) : null;
    let reason: string | null = null;
    if (!online) reason = "offline";
    else if (activeJobs >= capacityOf(db.settings.maxActiveJobsPerRider)) reason = "busy";
    else if (db.jobs.some((j) => j.courierId === r.id && j.status === "picked")) reason = "carrying_order";
    else if (activeJobs > 0 && !demoFits(db, r.id, order?.vendorId)) reason = "batch_mismatch";
    else if ((job.declinedBy ?? []).includes(r.id)) reason = "declined";
    else if (!pickup) reason = "no_pickup_point";
    else if (!home) reason = "no_location";
    else if (forOffer && db.jobs.some((j) => j.id !== job.id && j.offeredTo === r.id && liveOffer(j, now))) reason = "has_offer";
    else if (forOffer && job.offeredTo === r.id && liveOffer(job, now)) reason = "offered_now";
    else if (forOffer && (job.offeredBefore ?? []).includes(r.id)) reason = "already_offered";
    else if (route && route.distanceM > dispatchCfg(db).radiusM) reason = "too_far";
    return {
      courierId: r.id,
      name: r.name,
      activeJobs,
      distanceM: route ? route.distanceM : null,
      alongPaths: route ? !route.approximate : false,
      locationAt: home ? new Date(now).toISOString() : null,
      eligible: reason === null,
      reason,
    };
  });
  return out.sort((a, b) => (a.distanceM ?? Infinity) + a.activeJobs * 500 - ((b.distanceM ?? Infinity) + b.activeJobs * 500));
}

function toBoard(db: MockDb, job: CourierJob) {
  job.offeredTo = undefined;
  job.offerExpiresAt = undefined;
  notify(db, { role: "courier" }, "New delivery job", `${job.from} → ${job.to} · earn ${formatRs(job.payout)}`, "/courier/jobs");
}

/**
 * Offer an open job to the nearest eligible rider. Returns true when an offer was made; otherwise the
 * job is on the open board (and riders were told). Call inside `writeDb`.
 */
export function offerNext(db: MockDb, job: CourierJob, now = Date.now()): boolean {
  const cfg = dispatchCfg(db);
  const geo = demoGeoNow();
  if (job.status !== "open") return false;
  if (!cfg.enabled || !geo || (job.offerCount ?? 0) >= cfg.maxOffers) {
    toBoard(db, job);
    return false;
  }
  const best = demoCandidates(db, job, geo, now).find((c) => c.eligible);
  if (!best) {
    toBoard(db, job);
    return false;
  }
  job.offeredTo = best.courierId;
  job.offerExpiresAt = new Date(now + cfg.offerSeconds * 1000).toISOString();
  job.offerCount = (job.offerCount ?? 0) + 1;
  job.offeredBefore = [...new Set([...(job.offeredBefore ?? []), best.courierId])];
  notify(db, { userId: best.courierId }, "Delivery offered to you",
    `${job.from} → ${job.to} · earn ${formatRs(job.payout)}. Accept within ${cfg.offerSeconds} seconds.`, "/courier/jobs");
  return true;
}

/** Pass on every offer that ran out. Returns how many moved. */
export function expireOffers(db: MockDb, now = Date.now()): number {
  let n = 0;
  for (const j of db.jobs) {
    if (j.status === "open" && j.offeredTo && j.offerExpiresAt && new Date(j.offerExpiresAt).getTime() <= now) {
      j.offeredTo = undefined;
      j.offerExpiresAt = undefined;
      offerNext(db, j, now);
      n += 1;
    }
  }
  return n;
}

/** A rider declined, or went offline: give their live offers to the next rider. */
export function passOn(db: MockDb, riderId: string, now = Date.now()) {
  for (const j of db.jobs) {
    if (j.status === "open" && j.offeredTo === riderId) {
      j.offeredTo = undefined;
      j.offerExpiresAt = undefined;
      offerNext(db, j, now);
    }
  }
}

/** True while someone else holds a live offer on this job. */
export const reservedForOther = (job: CourierJob, riderId: string, now = Date.now()) =>
  liveOffer(job, now) && job.offeredTo !== riderId;
