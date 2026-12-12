/** Explore Food's demo data (lib/mock-data/canteens.ts) and rating labels (lib/rating.ts). */
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { CANTEEN_MENU, CANTEEN_VENDORS } from "../../lib/mock-data/canteens";
import { ratingInfo } from "../../lib/rating";

const TEN = [
  "Open Canteen",
  "Raahula Canteen",
  "Aluth Kalekade Canteen",
  "Gym Canteen",
  "Sky Canteen",
  "Walla Canteen",
  "Suziko",
  "Green Cafe Canteen",
  "StartupHub Grind Cafe",
  "Hela Bojuna Canteen",
];

test("the browser demo has the ten canteens, each with its own menu", () => {
  assert.deepEqual(CANTEEN_VENDORS.map((v) => v.name), TEN);
  const ids = new Set(CANTEEN_VENDORS.map((v) => v.id));
  assert.ok(CANTEEN_MENU.every((m) => ids.has(m.vendorId)));
  for (const v of CANTEEN_VENDORS) assert.ok(CANTEEN_MENU.some((m) => m.vendorId === v.id), v.name);
  assert.equal(new Set(CANTEEN_MENU.map((m) => m.id)).size, CANTEEN_MENU.length);
  const suzikoDosa = CANTEEN_MENU.filter((m) => m.vendorId === "v_suziko" && /dosa/i.test(m.name)).map((m) => m.name);
  assert.deepEqual(suzikoDosa.sort(), ["Dosa", "Masala Dosa"]);
});

test("every demo item has a stable demonstration rating from 4.1 to 5.0 and no invented reviews", () => {
  for (const m of CANTEEN_MENU) {
    assert.ok(m.rating >= 4.1 && m.rating <= 5.0, `${m.id} ${m.rating}`);
    assert.equal(m.reviewCount, 0, m.id);
  }
  assert.ok(new Set(CANTEEN_MENU.map((m) => m.rating)).size > 5);
});

// Dishes with no licensed photo yet: they show the shared default image. Shrink this list as photos are added.
const NO_PHOTO_YET = ["Cheese Kottu", "Curry Bun", "Egg Bun", "Fish Bun", "Sawan", "Seeni Sambol Bun", "Vegetable Bun", "Vegetable Cheese Kottu"];

test("dishes without a bundled photo are exactly the known ones", () => {
  const missing = [...new Set(CANTEEN_MENU.filter((m) => !m.image.startsWith("/")).map((m) => m.name))].sort();
  assert.deepEqual(missing, NO_PHOTO_YET);
});

test("bundled photos exist, and different dishes never share one", () => {
  const byImage = new Map<string, Set<string>>();
  for (const m of CANTEEN_MENU) {
    if (!m.image.startsWith("/")) continue;
    assert.ok(existsSync(join(process.cwd(), "public", m.image)), `${m.name}: ${m.image}`);
    const dish = m.name.replace(/^Plain /, "").replace(/ \(.*\)$/, "");
    byImage.set(m.image, (byImage.get(m.image) ?? new Set()).add(dish));
  }
  for (const [image, dishes] of byImage) assert.equal(dishes.size, 1, `${image} is used for ${[...dishes].join(", ")}`);
});

test("rating labels", () => {
  assert.deepEqual(ratingInfo({ rating: 4.6, reviewCount: 0 }), { rated: true, value: "4.6", note: "Demonstration rating" });
  assert.equal(ratingInfo({ rating: 4, reviewCount: 3 }).note, "From 3 customer reviews");
  assert.equal(ratingInfo({ rating: 0, reviewCount: 0 }).value, "New");
});
