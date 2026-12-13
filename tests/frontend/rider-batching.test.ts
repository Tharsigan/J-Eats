/** Phase 2 in the browser demo: several deliveries per rider (lib/demo/batching.ts, lib/api/courier.ts). */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, before, test } from "node:test";

import { acceptJob, completeJob, getDeliveries, pickUpJob } from "../../lib/api/courier";
import type { CampusGeo } from "../../lib/api/tracking";
import { capacityOf } from "../../lib/demo/batching";
import { setDemoGeo } from "../../lib/demo/geo";
import { readDb, writeDb } from "../../lib/mock-db/db";

const g = globalThis as unknown as { document?: { cookie: string } };
const as = (role: string, userId: string) => {
  g.document = { cookie: `jeats-token=${encodeURIComponent(`mock.${role}.${userId}`)}` };
};

before(() => setDemoGeo(JSON.parse(readFileSync(new URL("../../public/campus-geo.json", import.meta.url), "utf8")) as CampusGeo));
after(() => delete g.document);

test("capacity is the admin's setting, never above 10", () => {
  assert.equal(capacityOf(undefined), 1);
  assert.equal(capacityOf(4), 4);
  assert.equal(capacityOf(50), 10);
  assert.equal(capacityOf(0), 1);
});

test("a rider holds several deliveries, each collected and handed over on its own", async () => {
  // Two ready orders from the same counter, with counter numbers, each with an open job.
  const ids = writeDb((db) => {
    const base = db.orders.find((o) => o.id === "JE-1040")!;
    const out: { jobId: string; orderId: string; token: number }[] = [];
    for (const [i, id] of ["JE-9001", "JE-9002"].entries()) {
      db.orders.push({ ...base, id, courierId: undefined, status: "ready", pickupToken: 40 + i, handoverCode: undefined, jobId: `job_b${i}` });
      db.jobs.push({ id: `job_b${i}`, from: "Open Canteen", to: base.destination ?? "Library", payout: 20, distanceM: 0, items: 1,
        status: "open", orderId: id, createdAt: new Date().toISOString() });
      out.push({ jobId: `job_b${i}`, orderId: id, token: 40 + i });
    }
    return out;
  });
  as("courier", "u_cou");
  for (const x of ids) await acceptJob(x.jobId);
  const d = await getDeliveries();
  assert.ok(d.active >= 2 && d.capacity === 10 && d.remaining === d.capacity - d.active);
  assert.equal(d.route[0].kind, "pickup");
  const firstPickup = d.route.findIndex((s) => s.kind === "pickup");
  const firstDrop = d.route.findIndex((s) => s.kind === "dropoff" && ids.some((x) => x.jobId === s.jobId));
  assert.ok(firstPickup < firstDrop, "collect before delivering");
  assert.ok(d.deliveries.filter((x) => ids.some((y) => y.jobId === x.id)).every((x) => x.pickupCheck));

  await assert.rejects(pickUpJob(ids[0].jobId), (e: { code?: string }) => e.code === "pickup_token_required");
  await assert.rejects(pickUpJob(ids[0].jobId, String(ids[1].token)), (e: { code?: string }) => e.code === "pickup_token_wrong");
  await pickUpJob(ids[0].jobId, `#${ids[0].token}`);
  let db = readDb();
  assert.equal(db.orders.find((o) => o.id === ids[0].orderId)!.status, "out_for_delivery");
  assert.equal(db.orders.find((o) => o.id === ids[1].orderId)!.status, "ready");
  await pickUpJob(ids[1].jobId);
  await completeJob(ids[0].jobId);
  db = readDb();
  assert.equal(db.jobs.find((j) => j.id === ids[0].jobId)!.status, "delivered");
  assert.equal(db.jobs.find((j) => j.id === ids[1].jobId)!.status, "picked");
});
