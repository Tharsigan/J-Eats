import assert from "node:assert/strict";
import { test } from "node:test";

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

test("50% of the food only (Rs. 120 → 60/60), never the rider fee", () => {
  const q = cancelPreview(order({ status: "accepted" }));
  assert.equal(q.customerRefund, 60);
  assert.equal(q.cafeteriaKept, 60);
});

test("counter-paid cash delivery counts as paid only once the cafeteria verified it", () => {
  assert.equal(isCounterPaid(order({ payment: "cash" })), true);
  assert.equal(isCounterPaid(order({ payment: "cash", fulfillment: "pickup" })), false);
  assert.equal(foodPaid(order({ payment: "cash", paymentStatus: "pending" })), 0);
  assert.equal(foodPaid(order({ payment: "cash", paymentStatus: "paid" })), 120);
  assert.equal(cancelPreview(order({ payment: "cash", paymentStatus: "pending", status: "placed" })).customerRefund, 0);
});

test("the counter payment is due an hour before the slot", () => {
  const due = payBy({ slot: "12:30", scheduledFor: "2026-12-14", preOrder: true });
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
