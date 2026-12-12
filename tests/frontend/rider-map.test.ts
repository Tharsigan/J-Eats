import assert from "node:assert/strict";
import { test } from "node:test";
import { CAMPUS_PLACES, placeForName, placeForVendor } from "../../lib/campus-map/places";
import { NAV } from "../../lib/nav";

test("every canteen on the map can be found by its vendor id", () => {
  for (const p of CAMPUS_PLACES.filter((x) => x.category === "canteen")) {
    assert.equal(placeForVendor(p.vendorId)?.id, p.id);
  }
  assert.equal(placeForVendor("v_unknown"), undefined);
  assert.equal(placeForVendor(undefined), undefined);
});

test("a rider job's free-text place resolves to a map place when it clearly names one", () => {
  assert.equal(placeForName("Main Library")?.id, "main-library");
  assert.equal(placeForName("main library, 2nd floor")?.id, "main-library");
  assert.equal(placeForName("Library steps")?.id, "main-library");
  assert.equal(placeForName("Open Canteen")?.id, "open-canteen");
  assert.equal(placeForName("FMSC lobby")?.id, undefined, "two FMSC buildings: ambiguous, so no guess");
  assert.equal(placeForName("Somewhere else")?.id, undefined);
  assert.equal(placeForName("")?.id, undefined);
});

test("the rider workspace links the campus map and a profile", () => {
  const hrefs = NAV.courier.map((i) => i.href);
  for (const h of ["/courier", "/courier/jobs", "/courier/navigate", "/courier/map", "/courier/earnings", "/courier/profile"]) {
    assert.ok(hrefs.includes(h), h);
  }
  assert.ok(NAV.courier.filter((i) => i.tab).length <= 4, "the phone tab bar has room for four tabs and More");
});
