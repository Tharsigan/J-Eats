/** Phase 1 in the browser demo: reorder a finished order (lib/api/reorder.ts). */
import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import { canReorder, checkReorder, getReorderQuote } from "../../lib/api/reorder";
import { readDb, writeDb } from "../../lib/mock-db/db";

const g = globalThis as unknown as { document?: { cookie: string } };
const as = (role: string, userId: string) => {
  g.document = { cookie: `jeats-token=${encodeURIComponent(`mock.${role}.${userId}`)}` };
};
let orderId = "";
let vendorId = "";

before(() => {
  const o = readDb().orders.find((x) => x.customerId === "u_cus" && x.status === "delivered" && x.lines?.length)!;
  assert.ok(o, "seed has a delivered order for Mira");
  orderId = o.id;
  vendorId = o.vendorId!;
});
after(() => delete g.document);

test("only finished orders can be reordered", () => {
  assert.equal(canReorder({ status: "delivered" }), true);
  assert.equal(canReorder({ status: "cancelled" }), true);
  assert.equal(canReorder({ status: "preparing" }), false);
});

test("the owner gets today's prices; another customer gets 404", async () => {
  const itemId = readDb().orders.find((o) => o.id === orderId)!.lines![0].itemId;
  writeDb((db) => {
    db.menu.find((m) => m.id === itemId)!.price += 10;
  });
  as("customer", "u_cus");
  const q = await getReorderQuote(orderId);
  const item = readDb().menu.find((m) => m.id === itemId)!;
  assert.equal(q.lines.find((l) => l.itemId === itemId)!.unitPrice, item.price);
  assert.ok(q.menu.every((m) => m.vendorId === vendorId && m.available && m.stock > 0));
  as("customer", "u_cus_ac");
  await assert.rejects(getReorderQuote(orderId), (e: { status: number }) => e.status === 404);
  await assert.rejects(checkReorder(orderId, [{ itemId, quantity: 1, spice: "medium", notes: "" }]), (e: { status: number }) => e.status === 404);
});

test("edits are checked: other canteens, stock, limits and unavailable food are refused", async () => {
  as("customer", "u_cus");
  const db = readDb();
  const own = db.menu.filter((m) => m.vendorId === vendorId && m.available && m.stock > 1);
  const other = db.menu.find((m) => m.vendorId !== vendorId)!;
  const ok = await checkReorder(orderId, [
    { itemId: own[0].id, quantity: 2, spice: "hot", notes: "" },
    { itemId: own[1].id, quantity: 1, spice: "medium", notes: "" },
  ]);
  assert.equal(ok.subtotal, own[0].price * 2 + own[1].price);
  await assert.rejects(checkReorder(orderId, [{ itemId: other.id, quantity: 1, spice: "medium", notes: "" }]), /isn't sold by this cafeteria/);
  await assert.rejects(checkReorder(orderId, [{ itemId: own[0].id, quantity: 0, spice: "medium", notes: "" }]), /whole number/);
  await assert.rejects(checkReorder(orderId, [{ itemId: own[0].id, quantity: own[0].stock + 1, spice: "medium", notes: "" }]));
  writeDb((d) => {
    d.menu.find((m) => m.id === own[0].id)!.available = false;
  });
  const q = await getReorderQuote(orderId);
  assert.ok(!q.menu.some((m) => m.id === own[0].id));
  await assert.rejects(checkReorder(orderId, [{ itemId: own[0].id, quantity: 1, spice: "medium", notes: "" }]), /off the menu/);
});
