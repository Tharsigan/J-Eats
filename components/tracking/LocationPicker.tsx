"use client";

import { TrackingMap } from "./TrackingMap";
import { ApiError } from "@/lib/api/client";
import { getCampusGeo, resolveDropoff, type DropChoice, type LatLng, type ResolvedDropoff } from "@/lib/api/tracking";
import { distanceM, geoSupported, locateProgressively, type GeoFix } from "@/lib/geolocation";
import { useApi } from "@/lib/hooks/useApi";
import { cn } from "@/lib/utils";
import { Crosshair, MapPin, Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

export type PickedLocation = { choice: DropChoice; resolved: ResolvedDropoff };
type Mode = "current" | "map" | "search";

const MODES: { value: Mode; label: string; icon: typeof Crosshair }[] = [
  { value: "current", label: "Current location", icon: Crosshair },
  { value: "map", label: "Set on map", icon: MapPin },
  { value: "search", label: "Search on map", icon: Search },
];

/**
 * Where the rider should bring the food. Three ways, current location first:
 *  * Current location: the phone's GPS (asked once), progressively: a recent or approximate position
 *    first (shown as the blue dot, and used if it is within 150 m), then a precise one that moves the
 *    spot when it arrives. The map and the other two ways stay usable the whole time; picking a spot
 *    by hand stops the GPS from moving it.
 *  * Set on map: tap the campus map.
 *  * Search on map: campus buildings and drop-off points by name (J Eats' own data, no outside search).
 * The server checks every spot: it must be on campus, outside restricted areas, and is moved
 * to a nearby drop-off point or onto the nearest path, so riders get somewhere they can reach.
 */
export function LocationPicker({ onChange, initialMode = "current" }: { onChange: (p: PickedLocation | null) => void; initialMode?: Mode }) {
  const { data: geo } = useApi(getCampusGeo, [], 300_000);
  const [mode, setMode] = useState<Mode>(initialMode);
  const [picked, setPicked] = useState<PickedLocation | null>(null);
  const [focus, setFocus] = useState<LatLng | null>(null);
  const [status, setStatus] = useState("");
  // GPS progress for "Current location", shown under the map: what the person is waiting for.
  const [gps, setGps] = useState<{ text: string; tone: "muted" | "warn" } | null>(null);
  const [me, setMe] = useState<{ lat: number; lng: number; accuracyM: number } | null>(null);
  const stopLocating = useRef<() => void>(() => {});
  /** Bumped on every resolve and every hand-picked spot: a slower, older answer never wins. */
  const seq = useRef(0);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const asked = useRef(false);
  const onChangeRef = useRef(onChange);
  useEffect(() => {
    onChangeRef.current = onChange;
  });

  const resolve = useCallback(async (input: (LatLng & { place?: boolean }) | { dropLocationId: string }, choice: DropChoice) => {
    const id = ++seq.current;
    setError("");
    setStatus("Checking that spot…");
    try {
      const resolved = await resolveDropoff(input);
      if (id !== seq.current) return;
      const next = { choice, resolved };
      setPicked(next);
      setFocus({ lat: resolved.lat, lng: resolved.lng });
      onChangeRef.current(next);
      setStatus("");
    } catch (err) {
      if (id !== seq.current) return;
      setStatus("");
      setPicked(null);
      onChangeRef.current(null);
      setError(err instanceof ApiError || err instanceof Error ? err.message : "That spot can't be used.");
    }
  }, []);

  /** A spot chosen by hand (map tap, search): the GPS stops and never moves it. */
  const pickByHand = useCallback(
    (input: Parameters<typeof resolve>[0], choice: DropChoice) => {
      stopLocating.current();
      setGps(null);
      void resolve(input, choice);
    },
    [resolve],
  );

  const locateMe = useCallback(() => {
    setError("");
    stopLocating.current();
    if (!geoSupported()) {
      setGps(null);
      setError("This browser can't share your location. Set the spot on the map instead.");
      return;
    }
    setGps({ text: "Loading approximate location…", tone: "muted" });
    let used: GeoFix | null = null;
    const adopt = (f: GeoFix) => {
      const here = { lat: f.lat, lng: f.lng };
      // A better position nearby doesn't need the server again.
      if (used && distanceM(used, f) < 10) return;
      used = f;
      void resolve(here, { dropPin: here });
    };
    stopLocating.current = locateProgressively({
      onFix: (f, phase) => {
        const acc = Math.round(f.accuracy);
        setMe({ lat: f.lat, lng: f.lng, accuracyM: acc });
        if (phase === "approximate") {
          setGps({ text: `Improving location accuracy… (about ${acc} m so far)`, tone: "muted" });
          if (f.accuracy <= 150) adopt(f);
          else setFocus({ lat: f.lat, lng: f.lng });
          return;
        }
        if (f.accuracy > 150) {
          if (used) {
            // Keep the closer approximate spot it already chose.
            setGps({ text: "Couldn't improve the location further. If the spot isn't right, set it on the map.", tone: "warn" });
            return;
          }
          setGps(null);
          setError(`Your location is only accurate to about ${acc} m. Set the spot on the map instead.`);
          return;
        }
        setGps({ text: `Location acquired (±${acc} m).`, tone: "muted" });
        adopt(f);
      },
      onFail: (kind, hadFix) => {
        if (kind === "denied") {
          setGps(null);
          setError("Location is off for this site. Allow it in your browser, or set the spot on the map.");
        } else if (used) {
          setGps({ text: "Couldn't improve the location further. If the spot isn't right, set it on the map.", tone: "warn" });
        } else if (hadFix) {
          setGps(null);
          setError("Unable to retrieve a precise location. Set the spot on the map instead.");
        } else {
          setGps(null);
          setError("Unable to retrieve your location. Set the spot on the map instead.");
        }
      },
    });
  }, [resolve]);

  useEffect(() => () => stopLocating.current(), []);

  // Current location is the default: ask once when the picker opens in that mode.
  useEffect(() => {
    if (mode === "current" && !asked.current) {
      // Marked when it actually starts, so a mount that is undone at once (React's dev double run) still asks.
      const t = window.setTimeout(() => {
        asked.current = true;
        locateMe();
      }, 0);
      return () => window.clearTimeout(t);
    }
  }, [mode, locateMe]);

  const places = useMemo(() => {
    if (!geo) return [];
    const out: { key: string; name: string; hint: string; lat: number; lng: number; dropLocationId?: string }[] = [];
    for (const d of geo.dropoffs) {
      if (d.entrance) out.push({ key: `d-${d.id}`, name: d.name, hint: "Drop-off point", lat: d.entrance.lat, lng: d.entrance.lng, dropLocationId: d.id });
    }
    for (const l of geo.locations) {
      if (!l.isDropoff && l.entrance) out.push({ key: `l-${l.id}`, name: l.name, hint: l.kind === "cafeteria" ? "Canteen" : "Place", lat: l.entrance.lat, lng: l.entrance.lng });
    }
    for (const l of geo.labels) {
      if (!out.some((o) => o.name.toLowerCase() === l.name.toLowerCase())) out.push({ key: `p-${l.id}`, name: l.name, hint: l.category === "canteen" ? "Canteen" : l.category === "hostel" ? "Hostel" : "Building", lat: l.lat, lng: l.lng });
    }
    return out;
  }, [geo]);
  const q = query.trim().toLowerCase();
  // Stable props, so the map isn't redrawn while GPS progress text changes around it.
  const dropoff = useMemo(
    () => (picked ? { lat: picked.resolved.lat, lng: picked.resolved.lng, name: picked.resolved.name } : null),
    [picked],
  );
  const onMapPick = useCallback((p: LatLng) => pickByHand(p, { dropPin: p }), [pickByHand]);
  const matches = q ? places.filter((p) => p.name.toLowerCase().includes(q)).slice(0, 8) : places.slice(0, 8);

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="How to choose the delivery spot">
        {MODES.map(({ value, label, icon: Icon }) => (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={mode === value}
            onClick={() => {
              setMode(value);
              setError("");
              if (value === "current") locateMe();
              else {
                stopLocating.current();
                setGps(null);
              }
            }}
            className={cn(
              "flex flex-col items-center gap-1 rounded-xl border px-2 py-2.5 text-xs font-semibold transition-colors sm:flex-row sm:justify-center sm:text-sm",
              mode === value ? "border-brand bg-brand-soft text-text shadow-[0_0_0_1px_var(--brand)_inset]" : "border-border bg-surface text-muted hover:text-text",
            )}
          >
            <Icon className="h-4 w-4" aria-hidden />
            {label}
          </button>
        ))}
      </div>

      {mode === "search" && (
        <div>
          <input
            className="field w-full"
            placeholder="Search a building, canteen or drop-off point"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Search campus places"
          />
          <ul className="mt-1 max-h-44 overflow-y-auto rounded-xl border border-border bg-surface text-sm">
            {matches.map((p) => (
              <li key={p.key}>
                <button
                  type="button"
                  className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left hover:bg-surface-2"
                  onClick={() => {
                    setQuery(p.name);
                    setFocus({ lat: p.lat, lng: p.lng });
                    pickByHand(
                      p.dropLocationId ? { dropLocationId: p.dropLocationId } : { lat: p.lat, lng: p.lng, place: true },
                      p.dropLocationId
                        ? { dropLocationId: p.dropLocationId, destination: p.name }
                        : { dropPin: { lat: p.lat, lng: p.lng, place: true }, destination: p.name },
                    );
                  }}
                >
                  <span className="font-medium">{p.name}</span>
                  <span className="text-xs text-muted">{p.hint}</span>
                </button>
              </li>
            ))}
            {!matches.length && <li className="px-3 py-2 text-muted">No campus place by that name. Set the spot on the map instead.</li>}
          </ul>
        </div>
      )}

      <TrackingMap
        className="h-64"
        geo={geo}
        dropoff={dropoff}
        customer={me}
        focus={focus}
        onPick={mode === "map" ? onMapPick : undefined}
      />
      {mode === "map" && !picked && <p className="text-xs text-muted">Tap the map where the rider should meet you.</p>}
      {mode === "current" && gps && !status && (
        <p className={gps.tone === "warn" ? "note-warn rounded-xl px-3 py-2 text-sm" : "text-sm text-muted"} role="status">
          {gps.text}
        </p>
      )}
      {status && <p className="text-sm text-muted" role="status">{status}</p>}
      {picked && !status && (
        <p className="note-ok rounded-xl px-3 py-2 text-sm" role="status">
          Rider goes to <span className="font-semibold">{picked.resolved.name}</span>
          {picked.resolved.movedM && picked.resolved.movedM > 5
            ? picked.resolved.kind === "dropoff"
              ? ` (the drop-off point ${picked.resolved.movedM} m from your spot)`
              : ` (moved ${picked.resolved.movedM} m onto the nearest path)`
            : ""}
          .
        </p>
      )}
      {error && <p className="note-warn rounded-xl px-3 py-2 text-sm">{error}</p>}
    </div>
  );
}
