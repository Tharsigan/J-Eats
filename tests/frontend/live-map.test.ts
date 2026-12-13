import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { CAMPUS_PLACES } from "../../lib/campus-map/places";
import { MAP_PALETTE, boundsOf, cullLabels, labelMinZoom, labelRank, legTarget, tripSteps } from "../../lib/tracking/mapModel";

const geo = JSON.parse(readFileSync(new URL("../../public/campus-geo.json", import.meta.url), "utf8"));

test("the live map names every place on the illustrated campus map, Torch and the hostels included", () => {
  const names = new Set(geo.labels.map((l: { name: string }) => l.name));
  for (const p of CAMPUS_PLACES) assert.ok(names.has(p.name), p.name);
  for (const n of ["Torch", "Piyarathana Hostel", "Soratha Girls Hostel", "Darmapala Girls Hostel"]) assert.ok(names.has(n), n);
  // Every label sits on campus (inside the area the paths cover), not at 0,0.
  for (const l of geo.labels) assert.ok(l.lat > 6.85 && l.lat < 6.857 && l.lng > 79.897 && l.lng < 79.908, l.name);
});

test("the map has no tinted campus region and no dashed lines", () => {
  const src = readFileSync(new URL("../../components/tracking/TrackingMap.tsx", import.meta.url), "utf8");
  assert.doesNotMatch(src, /campus-fill|campus-line|line-dasharray/);
  for (const theme of ["light", "dark"] as const) {
    assert.ok(!Object.keys(MAP_PALETTE[theme]).includes("campus"), theme);
  }
});

test("the basemap holds building outlines and water only, no people", () => {
  const base = JSON.parse(readFileSync(new URL("../../public/campus-basemap.json", import.meta.url), "utf8"));
  assert.ok(base.features.length > 500);
  const kinds = new Set(base.features.map((f: { properties: { kind: string } }) => f.properties.kind));
  assert.deepEqual([...kinds].sort(), ["building", "water", "waterway"].filter((k) => kinds.has(k)).sort());
  assert.doesNotMatch(JSON.stringify(base.features.map((f: { properties: unknown }) => f.properties)), /name|phone|rider|customer/i);
});

test("canteens outrank buildings; the trip's canteen always shows", () => {
  const canteen = { id: "a", name: "Open Canteen", category: "canteen", lat: 0, lng: 0, vendorId: "v_open" };
  const court = { id: "b", name: "Tennis Court", category: "building", lat: 0, lng: 0 };
  const hall = { id: "c", name: "Main Library", category: "building", lat: 0, lng: 0 };
  assert.equal(labelRank(canteen, "v_open"), 0);
  assert.ok(labelRank(canteen) < labelRank(hall) && labelRank(hall) < labelRank(court));
  assert.equal(labelMinZoom(canteen, "v_open"), 0);
  assert.ok(labelMinZoom(court) > labelMinZoom(hall));
});

test("overlapping labels: the more important one wins, pins are never covered", () => {
  const box = (x: number) => ({ x, y: 0, w: 50, h: 12 });
  const kept = cullLabels([
    { id: "minor", rank: 3, box: box(10) },
    { id: "canteen", rank: 1, box: box(0) },
    { id: "far", rank: 2, box: box(200) },
    { id: "underPin", rank: 1, box: box(400) },
  ], [box(410)]);
  assert.deepEqual([...kept].sort(), ["canteen", "far"]);
});

test("trip steps follow the order: preparing, rider to canteen, picked up, on the way", () => {
  const at = (orderStatus: string, stage: Parameters<typeof tripSteps>[0]["stage"], hasRider = true, pickedUp = false) =>
    tripSteps({ orderStatus, stage, hasRider, pickedUp }).map((s) => `${s.label}:${s.state}`);
  assert.deepEqual(at("preparing", null, false), ["Preparing:now", "Finding a rider:next", "Picked up:next", "On the way to you:next"]);
  assert.deepEqual(at("ready", "to_pickup"), ["Food ready:done", "Rider to the canteen:now", "Picked up:next", "On the way to you:next"]);
  assert.deepEqual(at("ready", "at_pickup"), ["Food ready:done", "Rider at the canteen:done", "Picked up:now", "On the way to you:next"]);
  assert.deepEqual(at("out_for_delivery", "to_dropoff", true, true), ["Food ready:done", "Rider at the canteen:done", "Picked up:done", "On the way to you:now"]);
  assert.deepEqual(at("delivered", "ended", true, true).at(-1), "Delivered:done");
});

test("the camera frames the canteen first, then the drop-off", () => {
  assert.equal(legTarget(null, false), "pickup");
  assert.equal(legTarget("to_pickup", false), "pickup");
  assert.equal(legTarget("at_pickup", false), "pickup");
  assert.equal(legTarget("to_pickup", true), "dropoff");
  assert.equal(legTarget("to_dropoff", false), "dropoff");
  assert.deepEqual(boundsOf([{ lat: 1, lng: 2 }, null, { lat: 3, lng: 0 }]), [[0, 1], [2, 3]]);
  assert.equal(boundsOf([null, undefined]), null);
});

test("every canteen gets a pin at its spot on the campus map", async () => {
  const { vendorMapPoint } = await import("../../lib/api/tracking");
  const p = vendorMapPoint(geo, "v_open");
  assert.ok(p && p.name === "Open Canteen" && p.lat > 6.85);
  assert.equal(vendorMapPoint(geo, "v_nowhere"), null);
});

test("an older API server that sends only some places still gets every name from the site's own map", async () => {
  const { mergeLabels } = await import("../../lib/api/tracking");
  const old = geo.labels.filter((l: { source?: string }) => l.source === "osm").map((l: Record<string, unknown>) => ({ ...l, id: `x-${l.id}`, vendorId: undefined }));
  const merged = mergeLabels(old, geo.labels);
  assert.equal(merged.length, geo.labels.length);
  assert.ok(merged.some((l) => l.name === "Torch"));
});

test("a name never covers another place's dot, but may start at its own", () => {
  const kept = cullLabels(
    [{ id: "a", rank: 1, box: { x: 0, y: 0, w: 80, h: 12 } }, { id: "b", rank: 1, box: { x: 300, y: 0, w: 80, h: 12 } }],
    [{ x: 0, y: 0, w: 10, h: 10, owner: "a" }, { x: 340, y: 0, w: 10, h: 10, owner: "c" }],
  );
  assert.deepEqual([...kept], ["a"]);
});
