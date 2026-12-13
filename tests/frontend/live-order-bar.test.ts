/**
 * The customer's bottom bars and checkout rules: ETA windows (same rules as
 * backend/order_eta.py), one canteen per cart, the two-live-order cap, the cart's
 * conflict handling, and the popup watcher's "new since last look".
 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { etaWindow, minutesText, slotDate, stageText } from "../../lib/eta";
import { freshNotifications } from "../../lib/notificationWatch";
import { cartConflict, countsAsLive, liveOrderBlock, MAX_ACTIVE_ORDERS } from "../../lib/orderRules";
import { useCartStore } from "../../lib/stores/cart";
import { popupKind } from "../../lib/stores/popups";
import type { CartLine, Notification } from "../../lib/types";

const NOW = new Date("2026-12-13T06:00:00Z");
const mins = (w: { from: string; to: string }) => [
  (new Date(w.from).getTime() - NOW.getTime()) / 60_000,
  (new Date(w.to).getTime() - NOW.getTime()) / 60_000,
];

test("placed delivery: accept + queue + prep + rider pickup + walk, same numbers as the Flask API", () => {
  const w = etaWindow({ now: NOW, status: "placed", fulfillment: "delivery", slotAt: null, prepMinutes: 20, queueMinutes: 10, walkMinutes: 6 })!;
  assert.deepEqual(mins(w), [41, 54]);
  assert.equal(w.basis, "kitchen");
});

test("a later slot holds the window; a kitchen past the slot is flagged late", () => {
  const held = etaWindow({ now: NOW, status: "accepted", fulfillment: "delivery", slotAt: new Date(NOW.getTime() + 90 * 60_000), prepMinutes: 0, queueMinutes: 15, walkMinutes: 6 })!;
  assert.equal(held.basis, "slot");
  assert.deepEqual(mins(held), [88, 98]);
  const late = etaWindow({ now: NOW, status: "preparing", fulfillment: "pickup", slotAt: new Date(NOW.getTime() + 10 * 60_000), prepMinutes: 25 })!;
  assert.ok(late.late);
  assert.deepEqual(mins(late), [23, 33]);
});

test("the window narrows as the order moves on, follows live tracking, and ends when finished", () => {
  const widths = (["placed", "accepted", "preparing", "ready", "out_for_delivery"] as const).map((status) => {
    const [a, b] = mins(etaWindow({ now: NOW, status, fulfillment: "delivery", slotAt: null, prepMinutes: 10, walkMinutes: 8 })!);
    return b - a;
  });
  assert.deepEqual(widths, [...widths].sort((x, y) => y - x));
  const live = etaWindow({ now: NOW, status: "out_for_delivery", fulfillment: "delivery", slotAt: new Date(NOW.getTime() + 3_600_000), prepMinutes: 0, liveEta: new Date(NOW.getTime() + 7.5 * 60_000) })!;
  assert.equal(live.basis, "live");
  assert.deepEqual(mins(live), [6, 12]);
  assert.ok(etaWindow({ now: NOW, status: "ready", fulfillment: "pickup", slotAt: null, prepMinutes: 0 })!.readyNow);
  assert.equal(etaWindow({ now: NOW, status: "delivered", fulfillment: "pickup", slotAt: null, prepMinutes: 0 }), null);
});

test("helpers: minutes text, slot date and stage line", () => {
  assert.equal(minutesText({ from: new Date(NOW.getTime() + 12 * 60_000).toISOString(), to: new Date(NOW.getTime() + 20 * 60_000).toISOString() }, NOW), "12–20 min");
  const d = slotDate("12:30", "2026-12-20", undefined)!;
  assert.equal(d.getHours(), 12);
  assert.equal(d.getMinutes(), 30);
  assert.equal(slotDate(undefined, undefined, undefined), null);
  assert.equal(stageText("accepted", "delivery", "Central Canteen", 2), "Central Canteen accepted · 2 orders ahead");
  assert.equal(stageText("out_for_delivery", "delivery", "X"), "On the way to you");
});

test("one canteen per cart", () => {
  const lines = [{ vendorId: "v_cc", vendorName: "Central Canteen" }] as CartLine[];
  assert.equal(cartConflict(lines, "v_cc"), null);
  assert.deepEqual(cartConflict(lines, "v_fc"), { id: "v_cc", name: "Central Canteen" });
  assert.equal(cartConflict([{ itemId: "old" } as CartLine], "v_fc"), null); // an old saved cart without vendors
});

test("two live orders at most; later-day pre-orders don't count", () => {
  const today = new Date(2026, 11, 13, 10);
  const live = { status: "preparing" as const, vendorId: "v_cc" };
  const later = { status: "placed" as const, preOrder: true, scheduledFor: "2026-12-20", vendorId: "v_cc" };
  assert.equal(MAX_ACTIVE_ORDERS, 2);
  assert.ok(!countsAsLive(later, today));
  assert.ok(countsAsLive({ ...later, scheduledFor: "2026-12-13" }, today));
  assert.ok(!countsAsLive({ status: "delivered" }, today));
  assert.equal(liveOrderBlock([live, later], "v_cc", "Central Canteen", true, today), null);
  assert.match(liveOrderBlock([live, live], "v_fc", "Faculty Café", true, today)!, /2 live orders/);
  assert.equal(liveOrderBlock([live, live], "v_fc", "Faculty Café", false, today), null);
});

const line = (itemId: string, vendorId: string): Omit<CartLine, "id"> => ({
  itemId, vendorId, name: itemId, image: "", unitPrice: 100, quantity: 1, spice: "medium", notes: "", fulfillment: "pickup", slotId: null,
});

test("cart: food from another canteen opens the conflict instead of joining", () => {
  const cart = useCartStore.getState();
  cart.clear();
  assert.equal(cart.add(line("kottu", "v_cc")), "added");
  assert.equal(useCartStore.getState().add(line("kottu", "v_cc")), "added");
  assert.equal(useCartStore.getState().lines[0].quantity, 2);
  assert.equal(useCartStore.getState().add(line("rolls", "v_fc")), "conflict");
  assert.equal(useCartStore.getState().lines.length, 1);
  assert.equal(useCartStore.getState().conflict?.current.id, "v_cc");
  useCartStore.getState().replaceWithConflict();
  const after = useCartStore.getState();
  assert.deepEqual(after.lines.map((l) => l.itemId), ["rolls"]);
  assert.equal(after.conflict, null);
  after.clear();
});

const note = (id: string, read = false, title = "Order JE-1"): Notification => ({ id, title, body: "", at: "", read });

test("popup watcher: the first look pops nothing; later only new unread ones", () => {
  const first = freshNotifications([note("a"), note("b", true)], null);
  assert.deepEqual(first.fresh, []);
  const second = freshNotifications([note("c"), note("d", true), note("a"), note("b", true)], first.seen);
  assert.deepEqual(second.fresh.map((n) => n.id), ["c"]);
  const third = freshNotifications([note("c"), note("a")], second.seen);
  assert.deepEqual(third.fresh, []);
  assert.ok(!third.seen.has("d"));
});

test("popup kinds", () => {
  assert.equal(popupKind({ title: "New message from your rider · JE-1" }), "chat");
  assert.equal(popupKind({ title: "On the way · JE-1" }), "rider");
  assert.equal(popupKind({ title: "Order JE-1", href: "/customer/track?id=JE-1" }), "order");
  assert.equal(popupKind({ title: "Payout credited" }), "info");
});
