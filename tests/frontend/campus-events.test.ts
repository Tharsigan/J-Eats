/** Campus Events rules (lib/events/rules.ts): the 24-hour rule, the picker's red slots, Today/Upcoming and 3:4 crops. */
import assert from "node:assert/strict";
import { test } from "node:test";
import {
  ADVANCE_MESSAGE,
  campusMs,
  checkEventImageFile,
  checkSchedule,
  clock12,
  countdown,
  cropRect,
  dayState,
  earliestStart,
  endSlots,
  isThreeByFour,
  relativeDay,
  splitTodayUpcoming,
  startAllowed,
  timeSlots,
} from "../../lib/events/rules";

// 10 December 2026, 10:00 in Colombo.
const NOW = campusMs("2026-12-10", "10:00");

test("earliest start is now + 24 hours, in campus time", () => {
  assert.deepEqual(earliestStart(NOW), { date: "2026-12-11", time: "10:00" });
  assert.deepEqual(earliestStart(campusMs("2026-12-10", "18:00")), { date: "2026-12-11", time: "18:00" });
  // seconds are dropped, so "exactly 24 hours" still passes a moment later
  assert.deepEqual(earliestStart(NOW + 40_000), { date: "2026-12-11", time: "10:00" });
});

test("start date and time are checked together", () => {
  assert.equal(startAllowed("2026-12-11", "10:00", NOW), true); // exactly 24 h
  assert.equal(startAllowed("2026-12-11", "10:01", NOW), true); // 24 h 1 min
  assert.equal(startAllowed("2026-12-11", "09:00", NOW), false); // 23 h
  assert.equal(startAllowed("2026-12-10", "11:00", NOW), false); // 1 h, same day
  assert.equal(startAllowed("2026-12-10", "23:30", NOW), false);
  const evening = campusMs("2026-12-10", "18:00");
  assert.equal(startAllowed("2026-12-11", "09:00", evening), false);
  assert.equal(startAllowed("2026-12-11", "17:00", evening), false);
  assert.equal(startAllowed("2026-12-11", "18:00", evening), true);
});

test("calendar days: today blocked, the earliest day partial, later days open", () => {
  assert.equal(dayState("2026-12-09", NOW), "blocked");
  assert.equal(dayState("2026-12-10", NOW), "blocked");
  assert.equal(dayState("2026-12-11", NOW), "partial");
  assert.equal(dayState("2026-12-12", NOW), "open");
  assert.equal(dayState("2027-07-01", NOW), "blocked"); // more than 180 days ahead
});

test("time slots change with the chosen day", () => {
  const d11 = timeSlots("2026-12-11", NOW);
  assert.equal(d11.find((s) => s.time === "09:45")?.allowed, false);
  assert.equal(d11.find((s) => s.time === "10:00")?.allowed, true);
  assert.ok(timeSlots("2026-12-10", NOW).every((s) => !s.allowed));
  assert.ok(timeSlots("2026-12-12", NOW).every((s) => s.allowed));
  assert.deepEqual(endSlots("22:30").slice(0, 2), ["22:45", "23:00"]);
  assert.equal(endSlots("22:30").at(-1), "23:59");
});

test("checkSchedule matches the API's messages", () => {
  assert.equal(checkSchedule({ date: "2026-12-11", startTime: "09:00", endTime: "12:00" }, NOW)?.message, ADVANCE_MESSAGE);
  assert.equal(checkSchedule({ date: "2026-12-10", startTime: "15:00", endTime: "16:00" }, NOW)?.field, "startTime");
  assert.equal(checkSchedule({ date: "2026-12-09", startTime: "15:00", endTime: "16:00" }, NOW)?.field, "date");
  assert.equal(checkSchedule({ date: "2026-02-30", startTime: "15:00", endTime: "16:00" }, NOW)?.field, "date");
  assert.equal(checkSchedule({ date: "2026-12-12", startTime: "25:00", endTime: "16:00" }, NOW)?.field, "startTime");
  assert.equal(checkSchedule({ date: "2026-12-12", startTime: "15:00", endTime: "14:00" }, NOW)?.field, "endTime");
  assert.equal(checkSchedule({ date: "2026-12-11", startTime: "10:00", endTime: "12:00" }, NOW), null);
});

test("Today and the next seven days only", () => {
  const ev = (date: string, start = "12:00", end = "14:00", status = "approved") => ({
    date, status, endsAt: new Date(campusMs(date, end)).toISOString(), id: `${date}-${status}`,
  });
  const list = [ev("2026-12-10"), ev("2026-12-10", "08:00", "09:00"), ev("2026-12-11"), ev("2026-12-17"), ev("2026-12-18"),
    ev("2026-12-12", "12:00", "14:00", "pending"), ev("2026-12-12", "12:00", "14:00", "rejected"), ev("2026-12-09")];
  const { today, upcoming } = splitTodayUpcoming(list, NOW);
  assert.deepEqual(today.map((e) => e.id), ["2026-12-10-approved"]); // the 08:00 one has ended
  assert.deepEqual(upcoming.map((e) => e.date), ["2026-12-11", "2026-12-17"]);
});

test("labels", () => {
  assert.equal(relativeDay(0), "Today");
  assert.equal(relativeDay(1), "Tomorrow");
  assert.equal(relativeDay(5), "In 5 days");
  assert.equal(clock12("00:15"), "12:15 AM");
  assert.equal(clock12("14:05"), "2:05 PM");
  const start = new Date(campusMs("2026-12-12", "12:00")).toISOString();
  const end = new Date(campusMs("2026-12-12", "14:00")).toISOString();
  assert.equal(countdown(start, end, NOW), "Starts in 2d 2h");
  assert.equal(countdown(start, end, campusMs("2026-12-12", "13:00")), "Happening now");
  assert.equal(countdown(start, end, campusMs("2026-12-12", "15:00")), "Ended");
});

test("image files: JPG, JPEG, PNG, WebP up to 5 MB", () => {
  assert.equal(checkEventImageFile({ name: "a.jpeg", type: "image/jpeg", size: 1000 }), "");
  assert.equal(checkEventImageFile({ name: "a.webp", type: "image/webp", size: 1000 }), "");
  assert.match(checkEventImageFile({ name: "a.gif", type: "image/gif", size: 1000 }), /JPG/);
  assert.match(checkEventImageFile({ name: "a.png", type: "image/png", size: 6 * 1024 * 1024 }), /5 MB/);
});

test("crops are always 3:4 and inside the image, so nothing is stretched", () => {
  for (const [w, h] of [[1920, 1080], [1080, 1920], [1080, 1440], [500, 500], [4000, 3000]]) {
    for (const zoom of [1, 1.7, 3]) {
      for (const [fx, fy] of [[0, 0], [0.5, 0.5], [1, 1]]) {
        const r = cropRect(w, h, zoom, fx, fy);
        assert.ok(isThreeByFour(r.w, r.h), `${w}x${h} zoom ${zoom} -> ${r.w}x${r.h}`);
        assert.ok(r.x >= 0 && r.y >= 0 && r.x + r.w <= w + 1e-6 && r.y + r.h <= h + 1e-6);
      }
    }
  }
  assert.ok(isThreeByFour(1080, 1440));
  assert.ok(!isThreeByFour(1440, 1080));
  assert.ok(!isThreeByFour(1080, 1080));
});
