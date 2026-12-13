/** Phase 3 in the browser demo: Explore ads (approval, 24 h window) and featured foods (lib/api/promotions.ts). */
import assert from "node:assert/strict";
import { after, test } from "node:test";

import {
  approveAd,
  getMyFeatured,
  listLiveAds,
  listMyAds,
  listVendorFeatured,
  rejectAd,
  requestAd,
  setFeatured,
  withdrawAd,
} from "../../lib/api/promotions";
import { readDb, writeDb } from "../../lib/mock-db/db";

const g = globalThis as unknown as { document?: { cookie: string } };
const as = (role: string, userId: string) => {
  g.document = { cookie: `jeats-token=${encodeURIComponent(`mock.${role}.${userId}`)}` };
};
after(() => delete g.document);

const caf = () => readDb().users.find((u) => u.role === "cafeteria" && u.vendorId)!;
const admin = () => readDb().users.find((u) => u.role === "admin")!;
const jpeg = (bytes = 2000) => new Blob([new Uint8Array(bytes)], { type: "image/jpeg" });
const inHours = (h: number) => new Date(Date.now() + h * 3_600_000).toISOString();

test("ad requests: 24 h lead, image required, one per day, withdraw only while pending", async () => {
  as("cafeteria", caf().id);
  const base = { title: "Kottu night", description: "Twenty percent off every kottu after six.", image: jpeg() };
  await assert.rejects(requestAd({ ...base, startAt: inHours(3) }), (e: { status: number }) => e.status === 400);
  await assert.rejects(requestAd({ ...base, startAt: inHours(30), image: null }), (e: { status: number }) => e.status === 400);
  await assert.rejects(
    requestAd({ ...base, startAt: inHours(30), image: new Blob([new Uint8Array(10)], { type: "image/gif" }) }),
    (e: { status: number }) => e.status === 400,
  );
  const ad = await requestAd({ ...base, startAt: inHours(30) });
  assert.equal(ad.status, "pending");
  await assert.rejects(requestAd({ ...base, startAt: inHours(60) }), (e: { status: number }) => e.status === 409);
  const mine = await listMyAds();
  assert.equal(mine.rules.canSubmitToday, false);
  assert.equal((await withdrawAd(ad.id)).status, "withdrawn");
  await assert.rejects(withdrawAd(ad.id), (e: { status: number }) => e.status === 409);
  // A withdrawn request still uses up the day.
  await assert.rejects(requestAd({ ...base, startAt: inHours(60) }), (e: { status: number }) => e.status === 409);
});

test("only admins decide; pending and rejected never show; approved shows for exactly 24 h", async () => {
  const vendorId = caf().vendorId!;
  const mk = (id: string, status: "pending" | "rejected" | "approved", start?: string) => ({
    id, vendorId, title: id, description: "A description long enough.", imageUrl: "", image: "data:image/jpeg;base64,AA==",
    requestDay: `2000-01-0${id.length % 9}`, requestedStart: start ?? inHours(30), status, displayStatus: status,
    approvedStart: status === "approved" ? start : null, approvedEnd: status === "approved" ? new Date(new Date(start!).getTime() + 86_400_000).toISOString() : null,
  });
  writeDb((raw) => {
    const db = raw as typeof raw & { ads?: unknown[] };
    db.ads = [mk("ad_p", "pending"), mk("ad_rj", "rejected"), mk("ad_live", "approved", inHours(-2)), mk("ad_old", "approved", inHours(-30))];
  });
  const live = await listLiveAds();
  assert.deepEqual(live.ads.map((a) => a.id), ["ad_live"]);
  assert.ok(live.nextChangeAt && Math.abs(new Date(live.nextChangeAt).getTime() - (Date.now() + 22 * 3_600_000)) < 60_000);

  as("cafeteria", caf().id);
  await assert.rejects(approveAd("ad_p"), (e: { status: number }) => e.status === 403);
  as("admin", admin().id);
  // Overlaps the live ad of the same cafeteria.
  await assert.rejects(approveAd("ad_p", inHours(1)), (e: { status: number }) => e.status === 409);
  const ok = await approveAd("ad_p", inHours(25));
  assert.equal(new Date(ok.approvedEnd!).getTime() - new Date(ok.approvedStart!).getTime(), 86_400_000);
  assert.equal(ok.displayStatus, "scheduled");
  await assert.rejects(rejectAd("ad_p", "too late"), (e: { status: number }) => e.status === 409);
  assert.deepEqual((await listLiveAds()).ads.map((a) => a.id), ["ad_live"]);
});

test("featured foods: own available foods only, at most 3, unavailable ones hidden from customers", async () => {
  const vendorId = caf().vendorId!;
  as("cafeteria", caf().id);
  const own = readDb().menu.filter((m) => m.vendorId === vendorId && m.available && !m.autoHidden && m.stock > 0);
  assert.ok(own.length >= 4, "seed has 4 orderable foods");
  const other = readDb().menu.find((m) => m.vendorId !== vendorId)!;
  await assert.rejects(setFeatured(own.slice(0, 4).map((m) => m.id)), (e: { status: number }) => e.status === 400);
  await assert.rejects(setFeatured([other.id]), (e: { status: number }) => e.status === 404);
  const r = await setFeatured(own.slice(0, 3).map((m) => m.id));
  assert.equal(r.items.length, 3);

  writeDb((db) => {
    db.menu.find((m) => m.id === own[1].id)!.available = false;
  });
  const publicView = await listVendorFeatured(vendorId);
  assert.deepEqual(publicView.map((f) => f.itemId), [own[0].id, own[2].id]);
  const mine = await getMyFeatured();
  assert.equal(mine.items.find((f) => f.itemId === own[1].id)!.hiddenReason, "unavailable");
  // Prices are the menu's current price.
  writeDb((db) => {
    db.menu.find((m) => m.id === own[0].id)!.price = 777;
  });
  assert.equal((await listVendorFeatured(vendorId))[0].item.price, 777);
});
