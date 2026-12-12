/** Illustrated campus map data (lib/campus-map/places.ts): positions, assets, canteen links. */
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";
import { CAMPUS_PLACES, MAP_IMAGE, storeHref } from "../../lib/campus-map/places";
import { CANTEEN_VENDORS } from "../../lib/mock-data/canteens";

const publicFile = (url: string) => join(process.cwd(), "public", url);

test("every place has a unique id and sits on the map", () => {
  const ids = new Set(CAMPUS_PLACES.map((p) => p.id));
  assert.equal(ids.size, CAMPUS_PLACES.length);
  for (const p of CAMPUS_PLACES) {
    assert.ok(p.x > 0 && p.x < 1 && p.y > 0 && p.y < 1, `${p.id} is off the map`);
  }
});

test("the artwork and every photo exist", () => {
  assert.ok(existsSync(publicFile(MAP_IMAGE)));
  for (const p of CAMPUS_PLACES) {
    if (p.photo) assert.ok(existsSync(publicFile(p.photo)), `missing photo for ${p.id}`);
  }
});

test("each demo canteen is on the map once and opens its own store", () => {
  const canteens = CAMPUS_PLACES.filter((p) => p.category === "canteen");
  const vendorIds = canteens.map((p) => p.vendorId);
  assert.equal(new Set(vendorIds).size, vendorIds.length, "a canteen appears twice");
  assert.deepEqual([...vendorIds].sort(), CANTEEN_VENDORS.map((v) => v.id).sort());
  for (const p of canteens) {
    assert.ok(p.photo, `${p.id} has no photo`);
    assert.equal(storeHref(p.vendorId!), `/customer/explore?canteen=${p.vendorId}`);
  }
});

test("buildings open a panel with a photo; hostels are landmarks only", () => {
  // Named on the campus map but with no photo in Drive: shown by name only.
  const nameOnly = new Set(["faculty-of-computing", "gymnasium"]);
  for (const p of CAMPUS_PLACES.filter((x) => x.category === "building")) {
    if (nameOnly.has(p.id)) assert.equal(p.interactive, false, p.id);
    else assert.ok(p.interactive && p.photo, p.id);
    assert.equal(p.vendorId, undefined);
  }
  const hostels = CAMPUS_PLACES.filter((x) => x.category === "hostel");
  assert.ok(hostels.length > 0);
  for (const h of hostels) assert.equal(h.interactive, false, h.id);
});
