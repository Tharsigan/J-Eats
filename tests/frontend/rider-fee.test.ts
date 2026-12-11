/** Rider fee table (lib/riderFee.ts), mirroring backend/rider_fee.py: paid in cash, never above Rs. 60. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { RIDER_FEES, riderFeeFor } from "../../lib/riderFee";

test("fee by category and weather", () => {
  assert.equal(riderFeeFor("student", "normal"), 20);
  assert.equal(riderFeeFor("student", "rainy"), 30);
  assert.equal(riderFeeFor("academic", "normal"), 50);
  assert.equal(riderFeeFor("academic", "rainy"), 60);
  assert.equal(riderFeeFor("non-academic", "normal"), 10);
  assert.equal(riderFeeFor("non-academic", "rainy"), 30);
  assert.equal(riderFeeFor(undefined, undefined), 20);
});

test("never more than Rs. 60", () => {
  assert.equal(Math.max(...Object.values(RIDER_FEES).flatMap((r) => [r.normal, r.rainy])), 60);
});
