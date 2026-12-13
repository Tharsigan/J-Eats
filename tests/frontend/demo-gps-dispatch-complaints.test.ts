/**
 * Integration: the browser demo (mock mode) without a browser. Automatic rider assignment, the
 * simulated GPS and ETA, complaints, the rider location states, and that none of it calls the
 * J Eats API (demo data stays in the demo).
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, before, test } from "node:test";

import { assignJob, getDispatch, listDispatchCandidates, saveDispatchSettings } from "../../lib/api/admin";
import { advanceOrder } from "../../lib/api/cafeteria";
import {
  addComplaintMessage,
  getComplaint,
  investigateComplaint,
  listAdminComplaints,
  listMyComplaints,
  openComplaint,
  rejectComplaint,
  resolveComplaint,
} from "../../lib/api/complaints";
import { acceptJob, declineJob, listJobs, pickUpJob, sendPresence } from "../../lib/api/courier";
import type { CampusGeo } from "../../lib/api/tracking";
import { getOrderTracking, liveMapAvailable, simulatedGps, trackingAvailable } from "../../lib/api/tracking";
import { listLiveOrders } from "../../lib/api/orders";
import { setDemoGeo } from "../../lib/demo/geo";
import { simulatedTrip } from "../../lib/demo/gpsSim";
import { readDb, writeDb } from "../../lib/mock-db/db";
import { fromGeoError, fromServerAnswer, withFreshness, FRESH_MS } from "../../lib/riderLocation";

const g = globalThis as unknown as { document?: { cookie: string }; fetch: typeof fetch };
const realFetch = g.fetch;
let apiCalls: string[] = [];

function as(role: string, userId: string) {
  g.document = { cookie: `jeats-token=${encodeURIComponent(`mock.${role}.${userId}`)}` };
}

before(() => {
  setDemoGeo(JSON.parse(readFileSync(new URL("../../public/campus-geo.json", import.meta.url), "utf8")) as CampusGeo);
  // Anything that tries the network fails the isolation test below.
  g.fetch = (async (input: RequestInfo | URL) => {
    apiCalls.push(String(input));
    throw new Error("network is off in this test");
  }) as typeof fetch;
});

after(() => {
  g.fetch = realFetch;
  delete g.document;
});

test("the demo uses simulated GPS, never the real tracking API", () => {
  assert.equal(trackingAvailable(), false);
  assert.equal(simulatedGps(), true);
  assert.equal(liveMapAvailable(), true);
});

test("demo automatic assignment: nearest rider gets a timed offer, decline passes it on, then the board", async () => {
  writeDb((db) => {
    db.settings.maxActiveJobsPerRider = 1; // one at a time (riders may hold up to 10 by default)
    db.users.find((u) => u.id === "u_cou_pending")!.verificationStatus = "approved";
    const o = db.orders.find((x) => x.id === "JE-1044")!;
    o.status = "preparing";
  });
  as("cafeteria", "u_caf_open");
  await advanceOrder("JE-1044", "ready");
  let job = readDb().jobs.find((j) => j.orderId === "JE-1044")!;
  as("admin", "u_adm");
  const ranked = await listDispatchCandidates(job.id);
  const busy = ranked.find((c) => c.courierId === "u_cou_2")!;
  assert.equal(busy.reason, "busy", "u_cou_2 holds JE-1040 and the admin allows one delivery at a time here");
  const first = ranked.find((c) => c.courierId !== "u_cou_2")!;
  const second = ranked.find((c) => c.courierId !== "u_cou_2" && c.courierId !== first.courierId)!;
  assert.ok(first.distanceM !== null && second.distanceM !== null && first.distanceM <= second.distanceM, "nearest first");
  assert.ok(first.alongPaths, "distance along campus paths");
  assert.equal(job.offeredTo, first.courierId);
  assert.ok(new Date(job.offerExpiresAt!).getTime() > Date.now());
  assert.ok(readDb().notifications.some((n) => n.userId === first.courierId && n.title === "Delivery offered to you"));

  // The other rider doesn't see it and can't take it while the offer is live.
  as("courier", second.courierId);
  assert.ok(!(await listJobs()).some((j) => j.id === job.id));
  await assert.rejects(acceptJob(job.id), /offered to another rider/);

  // The offered rider sees it with the countdown, declines, and it moves to the next rider.
  as("courier", first.courierId);
  assert.equal((await listJobs()).find((j) => j.id === job.id)?.offeredTo, first.courierId);
  await declineJob(job.id);
  job = readDb().jobs.find((j) => j.id === job.id)!;
  assert.equal(job.offeredTo, second.courierId);

  // When the offer runs out with nobody left to ask, the job goes to the open board.
  writeDb((db) => {
    db.jobs.find((j) => j.id === job.id)!.offerExpiresAt = new Date(Date.now() - 1000).toISOString();
  });
  as("courier", second.courierId);
  const board = await listJobs();
  job = readDb().jobs.find((j) => j.id === job.id)!;
  assert.equal(job.offeredTo, undefined, "no more eligible riders: open board");
  assert.ok(board.some((j) => j.id === job.id), "now on the board for everyone who hasn't declined");
});

test("demo manual assignment by an admin, then the simulated rider walks the route and the ETA counts down", async () => {
  const job = readDb().jobs.find((j) => j.orderId === "JE-1044")!;
  as("admin", "u_adm");
  await assert.rejects(assignJob(job.id, "u_cou_2"), /already on a delivery/);
  await assignJob(job.id, "u_cou");
  let db = readDb();
  const order = db.orders.find((o) => o.id === "JE-1044")!;
  assert.equal(order.courierId, "u_cou");
  const acceptedAt = new Date(db.jobs.find((j) => j.id === job.id)!.acceptedAt!).getTime();
  const geo = JSON.parse(readFileSync(new URL("../../public/campus-geo.json", import.meta.url), "utf8")) as CampusGeo;

  const t1 = simulatedTrip(db, order, geo, acceptedAt + 20_000).view;
  const t2 = simulatedTrip(db, order, geo, acceptedAt + 60_000).view;
  assert.equal(t1.simulated, true);
  assert.ok(t1.flags?.includes("simulated"));
  assert.equal(t1.stage, "to_pickup");
  assert.ok(t1.riderPosition && t2.riderPosition, "a simulated position");
  assert.ok((t2.remainingM ?? 0) < (t1.remainingM ?? 0), "moves along the route");
  assert.ok(t1.route && t1.route.coordinates.length > 2 && t1.route.approximate === false, "along campus paths, not a straight line");
  const atCounter = simulatedTrip(db, order, geo, acceptedAt + 3 * 3_600_000).view;
  assert.equal(atCounter.stage, "at_pickup");

  // Collected: now it heads to the drop-off and the ETA comes down as it walks.
  as("courier", "u_cou");
  await pickUpJob(job.id);
  db = readDb();
  const picked = db.orders.find((o) => o.id === "JE-1044")!;
  const pickedAt = new Date(db.jobs.find((j) => j.id === job.id)!.pickedAt!).getTime();
  const d1 = simulatedTrip(db, picked, geo, pickedAt + 10_000).view;
  const d2 = simulatedTrip(db, picked, geo, pickedAt + 70_000).view;
  assert.equal(d1.stage, "to_dropoff");
  assert.ok(new Date(d2.etaAt!).getTime() - (pickedAt + 70_000) < new Date(d1.etaAt!).getTime() - (pickedAt + 10_000));
  assert.equal(simulatedTrip(db, picked, geo, pickedAt + 3 * 3_600_000).view.stage, "at_dropoff");

  // The customer's tracking page and ETA bar follow it; another customer can't see it.
  as("customer", "u_cus_na");
  const mine = await getOrderTracking("JE-1044");
  assert.equal(mine?.simulated, true);
  const bar = (await listLiveOrders()).orders.find((o) => o.orderId === "JE-1044");
  assert.ok(bar && bar.eta.basis === "live", "the bar uses the simulated rider's ETA");
  as("customer", "u_cus");
  await assert.rejects(getOrderTracking("JE-1044"), /not found/i);
});

test("demo complaints: submit, history, investigate, reply, refund once from the cafeteria, reject", async () => {
  as("customer", "u_cus");
  await assert.rejects(openComplaint("JE-1043", { category: "food_quality", description: "Cold and soggy rice today." }), /hasn't accepted/);
  const c = await openComplaint("JE-1036", { category: "missing_item", description: "The drink was missing from my bag.", requestedAmount: 150 });
  assert.equal(c.status, "open");
  await assert.rejects(openComplaint("JE-1036", { category: "other", description: "Another problem with it." }), /already have an open complaint/);
  assert.equal((await listMyComplaints())[0].id, c.id);

  as("admin", "u_adm");
  assert.ok((await listAdminComplaints()).some((x) => x.id === c.id));
  await investigateComplaint(c.id, "Called the canteen.");
  await addComplaintMessage(c.id, "Checking CCTV, internal only.", true);
  await addComplaintMessage(c.id, "Sorry, we're checking with the canteen.");
  as("customer", "u_cus");
  const seen = await getComplaint(c.id);
  assert.equal(seen.status, "investigating");
  assert.ok(seen.events!.some((e) => e.body === "Sorry, we're checking with the canteen."));
  assert.ok(!seen.events!.some((e) => e.internal), "internal notes stay with admins");
  assert.ok(readDb().notifications.some((n) => n.userId === "u_cus" && n.title.startsWith("J Eats support replied")));

  as("admin", "u_adm");
  assert.equal((await getComplaint(c.id)).refundable, 750);
  await assert.rejects(resolveComplaint(c.id, "Rider dropped it.", "rider", 100), /cafeteria at fault/);
  await assert.rejects(resolveComplaint(c.id, "Too much.", "cafeteria", 751), /At most/);
  const before = readDb().wallets.u_cus.balance;
  const done = await resolveComplaint(c.id, "The canteen confirmed it. Sorry!", "cafeteria", 150);
  assert.equal(done.status, "resolved");
  assert.equal(readDb().wallets.u_cus.balance, before + 150);
  const order = readDb().orders.find((o) => o.id === "JE-1036")!;
  assert.equal(order.paymentStatus, "part_refunded");
  assert.equal(order.refunds?.filter((r) => r.kind === "complaint").length, 1);
  await assert.rejects(resolveComplaint(c.id, "Again", "cafeteria", 10), /already closed/);

  // A second complaint on the same order can't refund again.
  as("customer", "u_cus");
  const c2 = await openComplaint("JE-1036", { category: "food_quality", description: "And the rice was cold too." });
  as("admin", "u_adm");
  assert.equal((await getComplaint(c2.id)).refundable, 0);
  await assert.rejects(resolveComplaint(c2.id, "Refund once only.", "cafeteria", 10), /Nothing more/);
  await rejectComplaint(c2.id, "Already refunded for this order.");
  as("customer", "u_cus");
  assert.equal((await getComplaint(c2.id)).status, "rejected");
  assert.equal(readDb().wallets.u_cus.balance, before + 150, "reject moves no money");
});

test("rider location states: blocked, no fix, not used, stale", () => {
  assert.deepEqual(fromGeoError(1), { kind: "denied" });
  assert.deepEqual(fromGeoError(2), { kind: "unavailable" });
  assert.deepEqual(fromGeoError(3), { kind: "unavailable" });
  const now = Date.now();
  assert.equal(fromServerAnswer({ used: true }, 8, now).kind, "sharing");
  assert.deepEqual(fromServerAnswer({ used: false, reason: "outside_campus" }, 8, now), { kind: "not_used", reason: "outside_campus", at: now, accuracyM: 8 });
  assert.equal(withFreshness({ kind: "sharing", at: now, accuracyM: 8 }, now + FRESH_MS - 1).kind, "sharing");
  assert.equal(withFreshness({ kind: "sharing", at: now, accuracyM: 8 }, now + FRESH_MS + 1).kind, "stale");
});

test("the demo never called the network, and never sends a position", async () => {
  as("courier", "u_cou");
  assert.deepEqual(await sendPresence({ lat: 6.85, lng: 79.9, accuracy: 5 }), { used: false, reason: "demo" });
  assert.deepEqual(apiCalls, []);
  apiCalls = [];
});

test("admins see and change the automatic assignment settings; switched off, jobs go straight to the board", async () => {
  as("admin", "u_adm");
  const { settings } = await getDispatch();
  assert.deepEqual(settings, { autoDispatch: true, offerSeconds: 60, maxOffers: 3, presenceFreshSeconds: 120, radiusM: 3000 });
  await assert.rejects(saveDispatchSettings({ ...settings, offerSeconds: 5 }), /between 15 and 600/);
  await saveDispatchSettings({ ...settings, autoDispatch: false, offerSeconds: 45 });
  assert.equal((await getDispatch()).settings.offerSeconds, 45);
  writeDb((db) => {
    db.orders.find((x) => x.id === "JE-1042")!.fulfillment = "delivery";
  });
  as("cafeteria", "u_caf_open");
  await advanceOrder("JE-1042", "ready");
  const job = readDb().jobs.find((j) => j.orderId === "JE-1042")!;
  assert.equal(job.offeredTo, undefined, "off: no personal offer");
  as("admin", "u_adm");
  await saveDispatchSettings({ ...settings });
  assert.equal((await getDispatch()).settings.autoDispatch, true);
});
