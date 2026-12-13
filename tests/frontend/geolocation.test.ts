/**
 * The shared GPS service (lib/geolocation) against a fake navigator.geolocation: one watch for every
 * subscriber, one request at a time, reuse of a fresh position, progressive approximate-then-precise
 * location, and permission denial, timeout and no-GPS answers that never leave the person waiting.
 */
import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";

import {
  distanceM,
  forgetLocation,
  GeoError,
  lastFix,
  locateProgressively,
  requestFix,
  watchPrecise,
  watchState,
  type GeoFailure,
  type GeoFix,
  type LocatePhase,
} from "../../lib/geolocation";

type Ok = (p: GeolocationPosition) => void;
type Err = (e: GeolocationPositionError) => void;
type Call = { ok: Ok; err?: Err; opts?: PositionOptions };

class FakeGeo {
  oneShots: Call[] = [];
  watches = new Map<number, Call>();
  cleared: number[] = [];
  private next = 1;
  getCurrentPosition(ok: Ok, err?: Err, opts?: PositionOptions) {
    this.oneShots.push({ ok, err, opts });
  }
  watchPosition(ok: Ok, err?: Err, opts?: PositionOptions) {
    const id = this.next++;
    this.watches.set(id, { ok, err, opts });
    return id;
  }
  clearWatch(id: number) {
    this.cleared.push(id);
    this.watches.delete(id);
  }
}

const pos = (lat: number, lng: number, accuracy: number, t = Date.now()) =>
  ({ coords: { latitude: lat, longitude: lng, accuracy, heading: null, speed: null }, timestamp: t }) as unknown as GeolocationPosition;
const geoErr = (code: 1 | 2 | 3) => ({ code, message: "x", PERMISSION_DENIED: 1, POSITION_UNAVAILABLE: 2, TIMEOUT: 3 }) as GeolocationPositionError;
const tick = () => new Promise((r) => setTimeout(r, 0));

let fake: FakeGeo;
const g = globalThis as Record<string, unknown>;

beforeEach(() => {
  fake = new FakeGeo();
  Object.defineProperty(globalThis, "navigator", { value: { geolocation: fake }, configurable: true, writable: true });
  g.window = { isSecureContext: true, setTimeout, clearTimeout };
  forgetLocation();
});
afterEach(() => {
  forgetLocation();
});

test("two subscribers share one high-accuracy watch, which stops when the last one leaves", async () => {
  const a: GeoFix[] = [];
  const b: GeoFix[] = [];
  const stopA = watchPrecise({ onFix: (f) => a.push(f) });
  const stopB = watchPrecise({ onFix: (f) => b.push(f) });
  assert.equal(fake.watches.size, 1, "one browser watch");
  const [[id, w]] = [...fake.watches];
  assert.equal(w.opts?.enableHighAccuracy, true);
  w.ok(pos(7.2531, 80.5921, 8, 1000));
  w.ok(pos(7.2531, 80.5921, 8, 1000)); // the browser repeating itself
  assert.equal(a.length, 1);
  assert.equal(b.length, 1);
  stopA();
  assert.deepEqual(watchState(), { running: true, subscribers: 1 });
  stopB();
  assert.deepEqual(watchState(), { running: false, subscribers: 0 });
  assert.deepEqual(fake.cleared, [id]);
});

test("a subscriber joining gets the latest precise position at once", async () => {
  const stop1 = watchPrecise({ onFix: () => {} });
  const [[, w]] = [...fake.watches];
  w.ok(pos(7.25, 80.59, 6));
  const got: GeoFix[] = [];
  const stop2 = watchPrecise({ onFix: (f) => got.push(f) });
  await tick();
  assert.equal(got.length, 1);
  assert.equal(got[0].accuracy, 6);
  stop1();
  stop2();
});

test("one-shot requests at the same time share one browser request, and a fresh fix is reused", async () => {
  const p1 = requestFix(true, { timeoutMs: 8000, maximumAgeMs: 5000 });
  const p2 = requestFix(true, { timeoutMs: 8000, maximumAgeMs: 5000 });
  assert.equal(fake.oneShots.length, 1);
  fake.oneShots[0].ok(pos(7.25, 80.59, 9));
  const [f1, f2] = await Promise.all([p1, p2]);
  assert.equal(f1, f2);
  assert.equal(f1.precise, true);
  const f3 = await requestFix(true, { timeoutMs: 8000, maximumAgeMs: 5000 });
  assert.equal(f3, f1);
  assert.equal(fake.oneShots.length, 1, "no second GPS request");
});

test("an approximate position never answers a precise request", async () => {
  const c = requestFix(false, { timeoutMs: 6000, maximumAgeMs: 300_000 });
  fake.oneShots[0].ok(pos(7.25, 80.59, 400));
  await c;
  void requestFix(true, { timeoutMs: 8000, maximumAgeMs: 5000 });
  assert.equal(fake.oneShots.length, 2, "precise asks the GPS");
  assert.equal(fake.oneShots[1].opts?.enableHighAccuracy, true);
  assert.equal(lastFix(5000, { precise: true }), null);
});

test("progressive: approximate first, then precise; then nothing more", async () => {
  const seen: [number, LocatePhase][] = [];
  const fails: GeoFailure[] = [];
  locateProgressively({ onFix: (f, ph) => seen.push([f.accuracy, ph]), onFail: (k) => fails.push(k) }, { deadlineMs: 50 });
  assert.equal(fake.oneShots.length, 1);
  assert.equal(fake.oneShots[0].opts?.enableHighAccuracy, false);
  fake.oneShots[0].ok(pos(7.25, 80.59, 120));
  await tick();
  assert.equal(fake.oneShots.length, 2, "the precise request starts right after");
  assert.equal(fake.oneShots[1].opts?.enableHighAccuracy, true);
  fake.oneShots[1].ok(pos(7.2501, 80.5901, 7));
  await tick();
  await new Promise((r) => setTimeout(r, 70));
  assert.deepEqual(seen, [
    [120, "approximate"],
    [7, "precise"],
  ]);
  assert.deepEqual(fails, [], "no timeout after it finished");
});

test("progressive: a precise fix from seconds ago is the answer without asking the GPS", async () => {
  const p = requestFix(true, { timeoutMs: 8000, maximumAgeMs: 0 });
  fake.oneShots[0].ok(pos(7.25, 80.59, 5));
  await p;
  const seen: LocatePhase[] = [];
  locateProgressively({ onFix: (_f, ph) => seen.push(ph), onFail: () => assert.fail("no failure") });
  await tick();
  assert.deepEqual(seen, ["precise"]);
  assert.equal(fake.oneShots.length, 1);
});

test("progressive: permission denied ends at once", async () => {
  const fails: [GeoFailure, boolean][] = [];
  locateProgressively({ onFix: () => assert.fail("no fix"), onFail: (k, had) => fails.push([k, had]) }, { deadlineMs: 50 });
  fake.oneShots[0].err!(geoErr(1));
  await tick();
  await new Promise((r) => setTimeout(r, 70));
  assert.deepEqual(fails, [["denied", false]]);
  assert.equal(fake.oneShots.length, 1, "no precise request after a refusal");
});

test("progressive: approximate times out, precise unavailable: one failure, no fix", async () => {
  const fails: [GeoFailure, boolean][] = [];
  locateProgressively({ onFix: () => assert.fail("no fix"), onFail: (k, had) => fails.push([k, had]) });
  fake.oneShots[0].err!(geoErr(3));
  await tick();
  fake.oneShots[1].err!(geoErr(2));
  await tick();
  assert.deepEqual(fails, [["unavailable", false]]);
});

test("progressive: approximate found, precise times out: the failure says a fix was shown", async () => {
  const fails: [GeoFailure, boolean][] = [];
  const fixes: LocatePhase[] = [];
  locateProgressively({ onFix: (_f, ph) => fixes.push(ph), onFail: (k, had) => fails.push([k, had]) });
  fake.oneShots[0].ok(pos(7.25, 80.59, 90));
  await tick();
  fake.oneShots[1].err!(geoErr(3));
  await tick();
  assert.deepEqual(fixes, ["approximate"]);
  assert.deepEqual(fails, [["timeout", true]]);
});

test("progressive: no answer at all (e.g. the prompt left open) is reported by the deadline, and a late fix still arrives", async () => {
  const fails: GeoFailure[] = [];
  const fixes: LocatePhase[] = [];
  locateProgressively({ onFix: (_f, ph) => fixes.push(ph), onFail: (k) => fails.push(k) }, { deadlineMs: 30 });
  await new Promise((r) => setTimeout(r, 50));
  assert.deepEqual(fails, ["timeout"]);
  fake.oneShots[0].ok(pos(7.25, 80.59, 60));
  await tick();
  assert.deepEqual(fixes, ["approximate"]);
});

test("progressive: cancelled (spot picked by hand) means later positions are ignored", async () => {
  const fixes: LocatePhase[] = [];
  const cancel = locateProgressively({ onFix: (_f, ph) => fixes.push(ph), onFail: () => {} });
  cancel();
  fake.oneShots[0].ok(pos(7.25, 80.59, 60));
  await tick();
  assert.deepEqual(fixes, []);
});

test("no GPS in this browser (or not https)", async () => {
  g.window = { isSecureContext: false, setTimeout, clearTimeout };
  await assert.rejects(requestFix(true, { timeoutMs: 1000, maximumAgeMs: 0 }), (e: unknown) => e instanceof GeoError && e.kind === "unsupported");
  const fails: GeoFailure[] = [];
  locateProgressively({ onFix: () => {}, onFail: (k) => fails.push(k) });
  await tick();
  assert.deepEqual(fails, ["unsupported"]);
  const errs: GeoFailure[] = [];
  watchPrecise({ onFix: () => {}, onError: (k) => errs.push(k) })();
  await tick();
  assert.deepEqual(errs, ["unsupported"]);
  assert.equal(fake.watches.size, 0);
});

test("watch errors reach every subscriber; forgetLocation drops the remembered position", async () => {
  const errs: GeoFailure[] = [];
  const stop = watchPrecise({ onFix: () => {}, onError: (k) => errs.push(k) });
  const [[, w]] = [...fake.watches];
  w.ok(pos(7.25, 80.59, 6));
  w.err!(geoErr(3));
  assert.deepEqual(errs, ["timeout"]);
  assert.ok(lastFix(10_000, { precise: true }));
  forgetLocation();
  assert.equal(lastFix(10_000), null);
  stop();
});

test("distanceM", () => {
  const d = distanceM({ lat: 7.2531, lng: 80.5921 }, { lat: 7.2541, lng: 80.5921 });
  assert.ok(Math.abs(d - 111.2) < 1, String(d));
});
