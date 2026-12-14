import assert from "node:assert/strict";
import { test } from "node:test";

import { PREP_STARTED_MESSAGE, canCancel, preparationStarted } from "../../lib/cancel";
import { cancelPreview, foodPaid, isCounterPaid, payBy } from "../../lib/settlement";
import type { Order } from "../../lib/types";

const order = (over: Partial<Order>): Order => ({
  id: "JE-1", customerName: "Mira", items: [], total: 120, status: "placed", fulfillment: "delivery",
  payment: "wallet", placedAt: "", paymentStatus: "paid", deliveryFee: 20, riderFeeCash: true, ...over,
});

test("full refund before the kitchen accepts", () => {
  const q = cancelPreview(order({}));
  assert.equal(q.customerRefund, 120);
  assert.equal(q.cafeteriaKept, 0);
});

test("after acceptance, before preparation: still 100% of the food (no 50% rule), never the rider fee", () => {
  const q = cancelPreview(order({ status: "accepted" }));
  assert.equal(q.customerRefund, 120);
  assert.equal(q.cafeteriaKept, 0);
  assert.equal(q.riderFee, 0);
});

test("counter-paid cash delivery counts as paid only once the cafeteria verified it", () => {
  assert.equal(isCounterPaid(order({ payment: "cash" })), true);
  assert.equal(isCounterPaid(order({ payment: "cash", fulfillment: "pickup" })), false);
  assert.equal(foodPaid(order({ payment: "cash", paymentStatus: "pending" })), 0);
  assert.equal(foodPaid(order({ payment: "cash", paymentStatus: "paid" })), 120);
  assert.equal(cancelPreview(order({ payment: "cash", paymentStatus: "pending", status: "placed" })).customerRefund, 0);
});

test("the counter payment is due 30 minutes before the slot", () => {
  const due = payBy({ slot: "12:00", scheduledFor: "2026-12-14", preOrder: true });
  assert.ok(due);
  assert.equal(due.getHours(), 11);
  assert.equal(due.getMinutes(), 30);
  assert.equal(payBy({}), undefined);
});

test("the server's quote wins when it sends one", () => {
  const cancelQuote = { stage: "accepted" as const, fault: "customer" as const, foodTotal: 120, foodPaid: 120, cafeteriaKept: 60,
    customerRefund: 60, riderCommitted: true, riderFee: 20, riderPayer: "customer" as const };
  assert.equal(cancelPreview(order({ status: "placed", cancelQuote })).riderFee, 20);
});

test("pre-orders and pay-at-the-cafeteria delivery are placed 60 minutes ahead, others 30", async () => {
  const { slotTooSoon } = await import("../../lib/api/menu");
  const { SLOT_LEAD_MINUTES, SAME_DAY_SLOT_LEAD_MINUTES } = await import("../../lib/orderTiming");
  const at = (h: number, m: number) => new Date(2026, 11, 14, h, m);
  const day = "2026-12-14";
  assert.equal(slotTooSoon("12:00", day, at(11, 0), SLOT_LEAD_MINUTES), false); // exactly 60 minutes
  assert.equal(slotTooSoon("12:00", day, at(11, 1), SLOT_LEAD_MINUTES), true);
  assert.equal(slotTooSoon("12:00", day, at(11, 30), SAME_DAY_SLOT_LEAD_MINUTES), false);
  assert.equal(slotTooSoon("12:00", day, at(11, 31)), true); // default: the 30-minute rule
});

test("customers can cancel only before preparation starts", () => {
  for (const status of ["placed", "accepted"] as const) {
    assert.equal(canCancel(order({ status }), "customer"), true);
    assert.equal(preparationStarted(order({ status })), false);
  }
  for (const status of ["preparing", "ready", "out_for_delivery"] as const) {
    assert.equal(canCancel(order({ status }), "customer"), false);
    assert.equal(preparationStarted(order({ status })), true);
  }
  assert.match(PREP_STARTED_MESSAGE, /cannot be cancelled once food preparation has started/);
});
