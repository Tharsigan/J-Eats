/**
 * Order cancellation (who may cancel when, reasons, what the customer reads), the bottom dock's
 * hide buttons, and "one place, one thing" on the live tracking map.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { CANCELLABLE, canCancel, cancelReason, cancelSummary, cancelledByText, reasonRequired } from "../../lib/cancel";
import { cartKey, dockView, useDockStore } from "../../lib/stores/dock";
import { duplicateLabels, metresBetween, type MapLabel } from "../../lib/tracking/mapModel";
import type { Order } from "../../lib/types";

const order = (over: Partial<Order>): Order => ({
  id: "JE-1", customerName: "Mira", vendorName: "Central Canteen", items: [], total: 400, status: "placed",
  fulfillment: "delivery", payment: "wallet", placedAt: "", paymentStatus: "paid", ...over,
});

test("who may cancel matches backend/order_flow.py TRANSITIONS", () => {
  const flow = readFileSync(new URL("../../backend/order_flow.py", import.meta.url), "utf8");
  const block = flow.slice(flow.indexOf("TRANSITIONS"), flow.indexOf("DEFAULT_SLOT"));
  for (const status of ["placed", "accepted", "preparing", "ready", "out_for_delivery"] as const) {
    const part = block.slice(block.indexOf(`"${status}": {`));
    const line = part.split("\n").find((l) => l.includes('"cancelled"')) ?? "";
    for (const role of ["customer", "cafeteria", "admin"] as const) {
      assert.equal(CANCELLABLE[role].includes(status), line.includes(`"${role}"`), `${role} @ ${status}`);
    }
  }
  assert.ok(canCancel(order({ status: "accepted" }), "customer"));
  assert.ok(!canCancel(order({ status: "preparing" }), "customer"));
  assert.ok(canCancel(order({ status: "ready" }), "cafeteria"));
  assert.ok(!canCancel(order({ status: "out_for_delivery" }), "cafeteria"));
  assert.ok(canCancel(order({ status: "out_for_delivery" }), "admin"));
  assert.ok(!canCancel(order({ status: "delivered" }), "admin"));
});

test("a cafeteria or support must give a reason; a customer may skip it", () => {
  assert.ok(reasonRequired("cafeteria") && reasonRequired("admin") && !reasonRequired("customer"));
  assert.deepEqual(cancelReason("customer", ""), { reason: "Cancelled by customer" });
  assert.deepEqual(cancelReason("customer", " Ordered by mistake "), { reason: "Ordered by mistake" });
  assert.ok("error" in cancelReason("cafeteria", ""));
  assert.ok("error" in cancelReason("cafeteria", "  x "));
  assert.deepEqual(cancelReason("cafeteria", "An item is sold out"), { reason: "An item is sold out" });
  assert.ok("error" in cancelReason("admin", ""));
});

test("the customer reads who cancelled and why", () => {
  const caf = order({ status: "cancelled", cancelledBy: "cafeteria", cancelReason: "Gas ran out" });
  assert.equal(cancelSummary(caf), "Central Canteen cancelled: Gas ran out");
  assert.equal(cancelSummary(caf, "cafeteria"), "You cancelled: Gas ran out");
  assert.equal(cancelledByText(order({ cancelledBy: "customer" })), "You cancelled");
  assert.equal(cancelledByText(order({ cancelledBy: "admin" })), "J Eats support cancelled");
  assert.equal(cancelledByText(order({ cancelledBy: "system" })), "Cancelled automatically");
  // Older answers carry it only in the settlement.
  assert.equal(cancelledByText(order({ settlement: { cancelledBy: "cafeteria" } as Order["settlement"] })), "Central Canteen cancelled");
});

test("hidden dock bars stay hidden on every page; the cart bar returns when the cart changes", () => {
  const live = [{ orderId: "JE-1" }, { orderId: "JE-2" }];
  const cart = [{ id: "c1", quantity: 1 }];
  let v = dockView(live, [], { show: true, key: cartKey(cart) }, null);
  assert.equal(v.orders.length, 2);
  assert.ok(v.showCart && v.hidden === 0);

  useDockStore.getState().hideOrder("JE-1");
  useDockStore.getState().hideCart(cartKey(cart));
  const s = useDockStore.getState();
  v = dockView(live, s.hiddenOrders, { show: true, key: cartKey(cart) }, s.hiddenCart);
  assert.deepEqual(v.orders.map((o) => o.orderId), ["JE-2"]);
  assert.equal(v.showCart, false);
  assert.equal(v.hidden, 2);

  // Adding an item brings the cart bar back; the hidden order stays hidden.
  const more = [...cart, { id: "c2", quantity: 1 }];
  v = dockView(live, s.hiddenOrders, { show: true, key: cartKey(more) }, s.hiddenCart);
  assert.ok(v.showCart && v.hidden === 1);

  useDockStore.getState().showAll();
  const t = useDockStore.getState();
  v = dockView(live, t.hiddenOrders, { show: true, key: cartKey(cart) }, t.hiddenCart);
  assert.ok(v.orders.length === 2 && v.showCart && v.hidden === 0);
});

test("every bottom bar has a hide button", () => {
  const src = readFileSync(new URL("../../components/layout/BottomDock.tsx", import.meta.url), "utf8");
  assert.match(src, /<Dismissable[\s\S]{0,120}hideOrder/);
  assert.match(src, /<Dismissable[\s\S]{0,120}hideCart/);
  assert.match(src, /Show .*hidden bar/);
});

const L = (id: string, name: string, lat: number, lng: number, extra: Partial<MapLabel> = {}): MapLabel => ({ id, name, category: "building", lat, lng, ...extra });

test("one place, one thing: no name label under a pin, no repeated names", () => {
  const canteen = L("c", "Central Canteen", 6.8530, 79.9020, { category: "canteen", vendorId: "v_cc" });
  const far = L("lib", "Main Library", 6.8545, 79.9045);
  const fmsc = L("f", "Faculty of Management Studies and Commerce", 6.8520, 79.9000);
  const twin = L("f2", "FMSC", 6.85205, 79.90005);
  // Pickup pin on the canteen (by vendor) and drop-off pin named like a place.
  const dup = duplicateLabels(
    [canteen, far, fmsc, twin],
    [{ lat: 6.85301, lng: 79.90201, vendorId: "v_cc" }, { lat: 6.8521, lng: 79.9002, name: "FMSC" }],
    "v_cc",
  );
  assert.ok(dup.has("c"), "canteen label under the pickup pin");
  assert.ok(dup.has("f") && dup.has("f2"), "drop-off named FMSC");
  assert.ok(!dup.has("lib"));
  // Without pins, the same name twice keeps one.
  const twice = duplicateLabels([fmsc, twin, far], []);
  assert.equal([...twice].length, 1);
  assert.ok(metresBetween(fmsc, twin) < 10);
});

test("the real campus labels have no repeated names", () => {
  const geo = JSON.parse(readFileSync(new URL("../../public/campus-geo.json", import.meta.url), "utf8"));
  assert.equal(duplicateLabels(geo.labels, []).size, 0);
});

test("the live map can hide place names and starts with the map credit folded", () => {
  const src = readFileSync(new URL("../../components/tracking/TrackingMap.tsx", import.meta.url), "utf8");
  assert.match(src, /Hide names/);
  assert.match(src, /classList\.remove\("maplibregl-compact-show"\)/);
  assert.match(src, /duplicateLabels\(/);
});
