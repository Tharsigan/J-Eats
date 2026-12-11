import assert from "node:assert/strict";
import { test } from "node:test";
import { RIDER_FEES, feeBreakdownText, rateProblem, rateTable, riderFeeQuote } from "../../lib/riderFee";

const rs = (n: number) => `Rs. ${n}`;

test("starting rates and their rain parts", () => {
  assert.deepEqual(riderFeeQuote("academic", "rainy"), { category: "academic", weather: "rainy", normal: 50, rainSurcharge: 10, final: 60 });
  assert.deepEqual(riderFeeQuote("non-academic", "rainy"), { category: "non-academic", weather: "rainy", normal: 10, rainSurcharge: 20, final: 30 });
  assert.equal(riderFeeQuote(undefined, "normal").final, 20); // no category recorded: student
  assert.equal(riderFeeQuote("student", undefined).rainSurcharge, 0);
});

test("rates from the settings replace the starting ones", () => {
  const table = rateTable([{ category: "student", normal: 25, rainy: 40 }]);
  assert.deepEqual(table.student, { normal: 25, rainy: 40 });
  assert.deepEqual(table.academic, RIDER_FEES.academic);
  assert.equal(riderFeeQuote("student", "rainy", table).rainSurcharge, 15);
  assert.deepEqual(rateTable(undefined), RIDER_FEES);
});

test("rate rules match the API", () => {
  assert.equal(rateProblem(20, 30), null);
  assert.match(rateProblem(40, 30) ?? "", /lower than the normal/);
  assert.match(rateProblem(-1, 30) ?? "", /negative/);
  assert.match(rateProblem(20, 101) ?? "", /up to/);
  assert.match(rateProblem(20.5, 30) ?? "", /whole rupees/);
  assert.match(rateProblem(Number.NaN, 30) ?? "", /Enter/);
});

test("breakdown text", () => {
  assert.equal(feeBreakdownText(riderFeeQuote("student", "rainy"), rs), "Rs. 30 (Rs. 20 + Rs. 10 rain)");
  assert.equal(feeBreakdownText(riderFeeQuote("student", "normal"), rs), "Rs. 20");
});
