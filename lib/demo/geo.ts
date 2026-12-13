/**
 * Browser demo only: campus geography for the simulated GPS (lib/demo/gpsSim.ts) and the demo's
 * automatic rider assignment (lib/demo/dispatch.ts).
 *
 * Reads public/campus-geo.json, the same OpenStreetMap-derived campus the live map uses, and finds
 * routes along its paths. It holds geography only. Nothing here is ever sent to the J Eats API.
 */
import type { CampusGeo, LatLng } from "../api/tracking";

export type Place = LatLng & { name: string };
export type Route = { coordinates: [number, number][]; distanceM: number; approximate: boolean };

let cached: CampusGeo | null = null;
let loading: Promise<CampusGeo | null> | null = null;
let graph: Graph | null = null;

/** Load the campus once per page. Resolves to null when the file can't load (the demo then skips GPS). */
export function loadDemoGeo(): Promise<CampusGeo | null> {
  if (cached) return Promise.resolve(cached);
  if (typeof fetch === "undefined") return Promise.resolve(null);
  loading ??= fetch("/campus-geo.json")
    .then((r) => (r.ok ? (r.json() as Promise<CampusGeo>) : null))
    .then((g) => {
      cached = g;
      graph = null;
      return g;
    })
    .catch(() => null)
    .finally(() => {
      loading = null;
    });
  return loading;
}

/** The campus if it has loaded already (synchronous code such as demo data writes). */
export const demoGeoNow = () => cached;

/** For tests: use this campus instead of fetching one. */
export function setDemoGeo(g: CampusGeo | null) {
  cached = g;
  graph = null;
}

export function metres(a: LatLng, b: LatLng): number {
  const R = 6_371_000;
  const toRad = (d: number) => (d * Math.PI) / 180;
  const dLat = toRad(b.lat - a.lat);
  const dLng = toRad(b.lng - a.lng);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a.lat)) * Math.cos(toRad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}

/** A canteen's spot on the campus map. */
export function vendorPlace(geo: CampusGeo, vendorId?: string): Place | null {
  const loc = geo.locations.find((l) => l.vendorId && l.vendorId === vendorId && l.entrance);
  if (loc?.entrance) return { ...loc.entrance, name: loc.name };
  const l = geo.labels.find((x) => x.category === "canteen" && x.vendorId && x.vendorId === vendorId);
  return l ? { lat: l.lat, lng: l.lng, name: l.name } : null;
}

const STOP = new Set(["the", "and", "of", "block", "steps", "entrance", "gate", "near", "side", "front", "building"]);
const words = (s: string) =>
  s.toLowerCase().replace(/[^a-z0-9 ]/g, " ").split(/\s+/).filter((w) => w.length >= 3 && !STOP.has(w));

function hash(s: string) {
  let h = 0;
  for (const ch of s) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return h;
}

/**
 * Where a typed destination is on campus: the campus place whose name shares the most words with it.
 * When nothing matches, a campus building picked from the order id stands in and `approximate` says so.
 */
export function destinationPlace(geo: CampusGeo, destination: string | undefined, key: string): Place & { approximate: boolean } {
  const places = geo.labels.filter((l) => l.category !== "canteen");
  const want = words(destination ?? "");
  let best: (typeof places)[number] | undefined;
  let bestScore = 0;
  for (const p of places) {
    const have = words(p.name);
    const score = want.filter((w) => have.some((h) => h.startsWith(w) || w.startsWith(h))).length;
    if (score > bestScore) {
      best = p;
      bestScore = score;
    }
  }
  if (best) return { lat: best.lat, lng: best.lng, name: best.name, approximate: false };
  const p = places[hash(key) % Math.max(1, places.length)];
  return { lat: p.lat, lng: p.lng, name: destination || p.name, approximate: true };
}

/** Where a demo rider waits: a hostel or building picked from the rider's id, so it stays put between visits. */
export function riderHome(geo: CampusGeo, riderId: string): Place {
  const spots = geo.labels.filter((l) => l.category === "hostel" || l.category === "building");
  const p = spots[hash(riderId) % Math.max(1, spots.length)];
  return { lat: p.lat, lng: p.lng, name: p.name };
}

// ------------------------------------------------------------------ routing along campus paths

type Graph = { nodes: LatLng[]; edges: Map<number, { to: number; m: number }[]> };

function buildGraph(geo: CampusGeo): Graph {
  const nodes: LatLng[] = [];
  const index = new Map<string, number>();
  const edges = new Map<number, { to: number; m: number }[]>();
  const node = (lng: number, lat: number) => {
    const k = `${lng.toFixed(6)},${lat.toFixed(6)}`;
    let i = index.get(k);
    if (i === undefined) {
      i = nodes.length;
      nodes.push({ lat, lng });
      index.set(k, i);
      edges.set(i, []);
    }
    return i;
  };
  const link = (a: number, b: number) => {
    if (a === b) return;
    const m = metres(nodes[a], nodes[b]);
    edges.get(a)!.push({ to: b, m });
    edges.get(b)!.push({ to: a, m });
  };
  for (const f of geo.paths?.features ?? []) {
    const g = f.geometry;
    const lines = g?.type === "LineString" ? [g.coordinates] : g?.type === "MultiLineString" ? g.coordinates : [];
    for (const line of lines) {
      let prev: number | null = null;
      for (const [lng, lat] of line as [number, number][]) {
        const i = node(lng, lat);
        if (prev !== null) link(prev, i);
        prev = i;
      }
    }
  }
  // Paths that stop a few metres short of each other still join.
  for (let a = 0; a < nodes.length; a++) {
    if (edges.get(a)!.length > 1) continue;
    for (let b = 0; b < nodes.length; b++) {
      if (a !== b && metres(nodes[a], nodes[b]) < 12 && !edges.get(a)!.some((e) => e.to === b)) link(a, b);
    }
  }
  return { nodes, edges };
}

function nearestNode(g: Graph, p: LatLng): number {
  let best = -1;
  let bestM = Infinity;
  g.nodes.forEach((n, i) => {
    const m = metres(n, p);
    if (m < bestM) {
      bestM = m;
      best = i;
    }
  });
  return best;
}

/** The shortest way along campus paths, or a straight line marked approximate when the paths don't connect. */
export function routeBetween(geo: CampusGeo, from: LatLng, to: LatLng): Route {
  const straight: Route = {
    coordinates: [[from.lng, from.lat], [to.lng, to.lat]],
    distanceM: Math.round(metres(from, to)),
    approximate: true,
  };
  graph ??= buildGraph(geo);
  const g = graph;
  if (!g.nodes.length) return straight;
  const s = nearestNode(g, from);
  const t = nearestNode(g, to);
  const dist = new Map<number, number>([[s, 0]]);
  const prev = new Map<number, number>();
  const done = new Set<number>();
  const queue: [number, number][] = [[0, s]];
  while (queue.length) {
    queue.sort((a, b) => a[0] - b[0]);
    const [d, u] = queue.shift()!;
    if (done.has(u)) continue;
    done.add(u);
    if (u === t) break;
    for (const e of g.edges.get(u) ?? []) {
      const nd = d + e.m;
      if (nd < (dist.get(e.to) ?? Infinity)) {
        dist.set(e.to, nd);
        prev.set(e.to, u);
        queue.push([nd, e.to]);
      }
    }
  }
  if (!done.has(t)) return straight;
  const path: number[] = [t];
  while (path[0] !== s) path.unshift(prev.get(path[0])!);
  const coords: [number, number][] = [[from.lng, from.lat], ...path.map((i) => [g.nodes[i].lng, g.nodes[i].lat] as [number, number]), [to.lng, to.lat]];
  let m = 0;
  for (let i = 1; i < coords.length; i++) m += metres({ lng: coords[i - 1][0], lat: coords[i - 1][1] }, { lng: coords[i][0], lat: coords[i][1] });
  return { coordinates: coords, distanceM: Math.round(m), approximate: false };
}

/** The point `along` metres into a route, and the metres left after it. */
export function pointAlong(r: Route, along: number): { at: LatLng; leftM: number; heading: number | null } {
  let walked = 0;
  for (let i = 1; i < r.coordinates.length; i++) {
    const a = { lng: r.coordinates[i - 1][0], lat: r.coordinates[i - 1][1] };
    const b = { lng: r.coordinates[i][0], lat: r.coordinates[i][1] };
    const seg = metres(a, b);
    if (walked + seg >= along && seg > 0) {
      const f = (along - walked) / seg;
      const heading = (Math.atan2(b.lng - a.lng, b.lat - a.lat) * 180) / Math.PI;
      return { at: { lat: a.lat + (b.lat - a.lat) * f, lng: a.lng + (b.lng - a.lng) * f }, leftM: Math.max(0, r.distanceM - along), heading: (heading + 360) % 360 };
    }
    walked += seg;
  }
  const last = r.coordinates[r.coordinates.length - 1];
  return { at: { lat: last[1], lng: last[0] }, leftM: 0, heading: null };
}
