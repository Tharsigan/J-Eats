/** Cafeteria opening hours (lib/hours.ts): 6:00 AM default, 8:00 PM hard limit, slots inside hours. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { checkHours, closesAtMinutes, hoursText, opensAtMinutes, slotOutsideHours, to24h, toMinutes } from "../../lib/hours";

test("reads the time formats cafeterias use", () => {
  assert.equal(toMinutes("7:00 PM"), 19 * 60);
  assert.equal(toMinutes("6 pm"), 18 * 60);
  assert.equal(toMinutes("18:30"), 18 * 60 + 30);
  assert.equal(toMinutes("12:15 AM"), 15);
  assert.equal(toMinutes("late"), null);
  assert.equal(hoursText(20 * 60), "8:00 PM");
  assert.equal(hoursText(6 * 60), "6:00 AM");
  assert.equal(to24h(6 * 60 + 5), "06:05");
});

test("defaults to 6:00 AM and never closes after 8:00 PM", () => {
  assert.equal(opensAtMinutes(undefined), 6 * 60);
  assert.equal(closesAtMinutes("9:00 PM"), 20 * 60);
  assert.equal(closesAtMinutes(undefined), 20 * 60);
  assert.equal(closesAtMinutes("6:30 PM"), 18 * 60 + 30);
});

test("refuses hours past 8:00 PM or back to front", () => {
  assert.equal(checkHours("06:00", "20:00"), null);
  assert.match(checkHours("06:00", "20:30") ?? "", /close by 8:00 PM/);
  assert.match(checkHours("19:00", "09:00") ?? "", /before the closing time/);
  assert.match(checkHours("soon", "18:00") ?? "", /Enter times/);
});

test("slots must fall inside opening hours", () => {
  const v = { opensAt: "7:00 AM", closesAt: "9:00 PM" };
  assert.equal(slotOutsideHours(v, "06:30"), true);
  assert.equal(slotOutsideHours(v, "07:00"), false);
  assert.equal(slotOutsideHours(v, "19:00"), false);
  assert.equal(slotOutsideHours(v, "20:00"), true);
});
