/**
 * The one place the app talks to the browser's GPS (navigator.geolocation). Every screen goes through
 * here, so the phone runs at most one watch and one request of each kind at a time, and a position one
 * screen already has is reused by the next instead of waiting for the GPS again.
 *
 * * `watchPrecise`: one shared high-accuracy watchPosition for live rider tracking and rider presence.
 *   It starts with the first subscriber and stops when the last one leaves.
 * * `requestFix`: a one-shot position; callers asking at the same time share one browser request,
 *   and a fresh enough position already in memory is returned at once.
 * * `locateProgressively`: for choosing a spot: a recent position or a quick approximate one first,
 *   then a precise one, each reported as it arrives.
 *
 * Positions are kept in memory only (never in storage) and for at most MAX_KEEP_MS. Nothing here sends
 * a position anywhere: each caller decides that, under its own consent rules. The browser demo's
 * simulated GPS (lib/demo) never comes through here.
 */

export type GeoFix = {
  lat: number;
  lng: number;
  /** Metres, as the browser reports it. */
  accuracy: number;
  /** When the position was taken (ms since epoch, the browser's timestamp). */
  t: number;
  heading: number | null;
  speed: number | null;
  /** true when it came from a high-accuracy request or watch; approximate (network/cell) positions are false. */
  precise: boolean;
};

export type GeoFailure = "unsupported" | "denied" | "unavailable" | "timeout";

export class GeoError extends Error {
  constructor(readonly kind: GeoFailure) {
    super(kind);
  }
}

/** Nothing older than this is ever reused. */
const MAX_KEEP_MS = 5 * 60_000;
/** The shared watch's options: what live rider tracking needs (it was the stricter of the two watches). */
const WATCH_OPTIONS: PositionOptions = { enableHighAccuracy: true, maximumAge: 2000, timeout: 20_000 };

export function geoSupported() {
  return typeof navigator !== "undefined" && "geolocation" in navigator && typeof window !== "undefined" && window.isSecureContext;
}

function failureOf(e: GeolocationPositionError): GeoFailure {
  return e.code === 1 ? "denied" : e.code === 3 ? "timeout" : "unavailable";
}

function toFix(p: GeolocationPosition, precise: boolean): GeoFix {
  return {
    lat: p.coords.latitude,
    lng: p.coords.longitude,
    accuracy: p.coords.accuracy,
    t: Math.round(p.timestamp) || Date.now(),
    heading: p.coords.heading ?? null,
    speed: p.coords.speed ?? null,
    precise,
  };
}

let latest: GeoFix | null = null;
/** Bumped by forgetLocation: an answer to a request made before that is not remembered. */
let generation = 0;
let latestPrecise: GeoFix | null = null;

function remember(f: GeoFix) {
  if (!latest || f.t >= latest.t) latest = f;
  if (f.precise && (!latestPrecise || f.t >= latestPrecise.t)) latestPrecise = f;
}

/** Metres between two points (haversine). */
export function distanceM(a: { lat: number; lng: number }, b: { lat: number; lng: number }) {
  const r = Math.PI / 180;
  const dLat = (b.lat - a.lat) * r;
  const dLng = (b.lng - a.lng) * r;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dLng / 2) ** 2;
  return 2 * 6_371_000 * Math.asin(Math.min(1, Math.sqrt(h)));
}

const age = (f: GeoFix, now = Date.now()) => Math.max(0, now - f.t);

/** The newest position no older than `maxAgeMs` (precise ones only when asked), or null. */
export function lastFix(maxAgeMs: number, opts: { precise?: boolean } = {}): GeoFix | null {
  const f = opts.precise ? latestPrecise : latest;
  return f && age(f) <= Math.min(maxAgeMs, MAX_KEEP_MS) ? f : null;
}

/** Drop the remembered positions (rider goes offline, location blocked). */
export function forgetLocation() {
  latest = null;
  latestPrecise = null;
  generation++;
  inflight.coarse = undefined;
  inflight.precise = undefined;
}

const inflight: { coarse?: Promise<GeoFix>; precise?: Promise<GeoFix> } = {};

/**
 * One position. A remembered one no older than `maximumAgeMs` comes back at once; otherwise callers
 * asking for the same accuracy at the same time share one browser request.
 */
export function requestFix(precise: boolean, opts: { timeoutMs: number; maximumAgeMs: number }): Promise<GeoFix> {
  const known = lastFix(opts.maximumAgeMs, { precise });
  if (known) return Promise.resolve(known); // for an approximate request, a precise position does too
  if (!geoSupported()) return Promise.reject(new GeoError("unsupported"));
  const key = precise ? "precise" : "coarse";
  const running = inflight[key];
  if (running) return running;
  const gen = generation;
  const p = new Promise<GeoFix>((resolve, reject) => {
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const f = toFix(pos, precise);
        if (gen === generation) remember(f);
        resolve(f);
      },
      (e) => reject(new GeoError(failureOf(e))),
      { enableHighAccuracy: precise, timeout: opts.timeoutMs, maximumAge: opts.maximumAgeMs },
    );
  }).finally(() => {
    if (inflight[key] === p) inflight[key] = undefined;
  });
  inflight[key] = p;
  return p;
}

export type WatchListener = { onFix: (f: GeoFix) => void; onError?: (kind: GeoFailure) => void };

const listeners = new Set<WatchListener>();
let watchId: number | null = null;

/**
 * Subscribe to the shared high-accuracy watch. A subscriber that joins while a recent precise position
 * is known gets it right away instead of waiting for the next one. Returns the unsubscribe function;
 * the watch stops when nobody is subscribed.
 */
export function watchPrecise(l: WatchListener): () => void {
  if (!geoSupported()) {
    queueMicrotask(() => l.onError?.("unsupported"));
    return () => {};
  }
  listeners.add(l);
  if (watchId === null) {
    watchId = navigator.geolocation.watchPosition(
      (pos) => {
        const f = toFix(pos, true);
        // Some browsers repeat the same position; it is news to nobody.
        if (latestPrecise && latestPrecise.t === f.t && latestPrecise.lat === f.lat && latestPrecise.lng === f.lng) return;
        remember(f);
        [...listeners].forEach((x) => x.onFix(f));
      },
      (e) => {
        const kind = failureOf(e);
        [...listeners].forEach((x) => x.onError?.(kind));
      },
      WATCH_OPTIONS,
    );
  }
  const known = lastFix(10_000, { precise: true });
  if (known) queueMicrotask(() => listeners.has(l) && l.onFix(known));
  return () => {
    listeners.delete(l);
    if (!listeners.size && watchId !== null) {
      navigator.geolocation.clearWatch(watchId);
      watchId = null;
    }
  };
}

/** For tests: is the shared watch running, and for how many subscribers. */
export const watchState = () => ({ running: watchId !== null, subscribers: listeners.size });

export type LocatePhase = "approximate" | "precise";

export type LocateHandlers = {
  /** A position, each one better than the last: first approximate (or remembered), then precise. */
  onFix: (f: GeoFix, phase: LocatePhase) => void;
  /** No precise position. With `hadFix` an approximate one was already reported. */
  onFail: (kind: GeoFailure, hadFix: boolean) => void;
};

/**
 * Find the person quickly, then precisely: a recent remembered position or the browser's approximate
 * one (network/cell, usually immediate), then a high-accuracy one. Never waits longer than
 * `deadlineMs` without saying so (a position that turns up later is still reported). Returns cancel.
 */
export function locateProgressively(
  h: LocateHandlers,
  opts: { coarseTimeoutMs?: number; preciseTimeoutMs?: number; deadlineMs?: number; preciseMaxAgeMs?: number } = {},
): () => void {
  const { coarseTimeoutMs = 6000, preciseTimeoutMs = 15_000, deadlineMs = 20_000, preciseMaxAgeMs = 10_000 } = opts;
  let done = false;
  let best: GeoFix | null = null;
  let preciseStarted = false;
  const timers: number[] = [];
  const finish = () => {
    done = true;
    timers.forEach((t) => window.clearTimeout(t));
  };
  const report = (f: GeoFix, phase: LocatePhase) => {
    if (done) return;
    if (phase === "approximate" && best && f.accuracy >= best.accuracy) return;
    best = f;
    if (phase === "precise") finish();
    h.onFix(f, phase);
  };
  const fail = (kind: GeoFailure) => {
    if (done) return;
    finish();
    h.onFail(kind, !!best);
  };

  if (!geoSupported()) {
    queueMicrotask(() => fail("unsupported"));
    return finish;
  }

  // 1. A precise position from moments ago is the answer; any recent one is a head start.
  const fresh = lastFix(preciseMaxAgeMs, { precise: true });
  if (fresh) {
    queueMicrotask(() => report(fresh, "precise"));
    return finish;
  }
  const recent = lastFix(60_000);
  if (recent) queueMicrotask(() => report(recent, "approximate"));

  // 3. The precise request: right after the approximate one answers, or after a moment if it is slow.
  const startPrecise = () => {
    if (preciseStarted || done) return;
    preciseStarted = true;
    requestFix(true, { timeoutMs: preciseTimeoutMs, maximumAgeMs: preciseMaxAgeMs }).then(
      (f) => report(f, "precise"),
      (e: unknown) => fail(e instanceof GeoError ? e.kind : "unavailable"),
    );
  };

  // 2. The approximate request: the browser's network position, or one it took in the last 5 minutes.
  requestFix(false, { timeoutMs: coarseTimeoutMs, maximumAgeMs: MAX_KEEP_MS }).then(
    (f) => {
      report(f, "approximate");
      startPrecise();
    },
    (e: unknown) => {
      const kind = e instanceof GeoError ? e.kind : "unavailable";
      if (kind === "denied" || kind === "unsupported") fail(kind);
      else startPrecise();
    },
  );
  timers.push(window.setTimeout(startPrecise, 1500));
  // Never leave the person waiting without an answer.
  timers.push(
    window.setTimeout(() => {
      if (done) return;
      // Say so, but keep listening: a position that arrives late is still welcome.
      h.onFail("timeout", !!best);
    }, deadlineMs),
  );
  return finish;
}
