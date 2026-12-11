"use client";

import { listLocations, LOCATIONS_POLL_MS } from "@/lib/api/locations";
import { useApi } from "@/lib/hooks/useApi";
import type { CampusLocation, MapPoint } from "@/lib/types";

/**
 * Approximate a campus pin for a place name (schematic only, not GPS).
 * Checks for a name match first, then each location's aliases (lowest
 * matchPriority first), and falls back to the first location.
 */
export function pinFor(points: CampusLocation[], name?: string): MapPoint | undefined {
  const n = (name ?? "").toLowerCase();
  const exact = points.find((p) => n.includes(p.name.toLowerCase()) || p.name.toLowerCase().includes(n));
  if (n && exact) return exact;
  if (n) {
    const byAlias = [...points]
      .sort((a, b) => a.matchPriority - b.matchPriority)
      .find((p) => p.aliases.some((alias) => n.includes(alias.toLowerCase())));
    if (byAlias) return byAlias;
  }
  return points[0];
}

/**
 * Schematic campus route between two named places. `progress` (0–1) moves the rider marker.
 */
export function CampusRoute({ from, to, progress = 0 }: { from?: string; to?: string; progress?: number }) {
  const { data: points, error } = useApi(() => listLocations(), [], LOCATIONS_POLL_MS);
  const a = points && pinFor(points, from);
  const b = points && pinFor(points, to);
  const t = Math.min(1, Math.max(0, progress));
  return (
    <svg
      viewBox="0 0 100 100"
      className="h-full w-full"
      role="img"
      aria-label={a && b ? `Route from ${a.name} to ${b.name}` : "Campus route"}
    >
      <rect x="8" y="12" width="84" height="76" rx="8" className="fill-[color-mix(in_srgb,var(--brand)_8%,transparent)] stroke-border" />
      <path d="M12 40 H88 M40 16 V84 M70 16 V84" className="stroke-border" fill="none" />
      {a && b ? (
        <>
          <polyline points={`${a.x},${a.y} ${b.x},${b.y}`} className="stroke-brand" fill="none" strokeWidth="1.4" strokeDasharray="2 1" />
          <circle cx={a.x} cy={a.y} r="3" className="fill-brand" />
          <circle cx={b.x} cy={b.y} r="3" className="fill-blue" />
          {t > 0 && t < 1 && (
            <circle cx={a.x + (b.x - a.x) * t} cy={a.y + (b.y - a.y) * t} r="2.2" className="fill-star stroke-white" strokeWidth="0.6" />
          )}
          <text x={a.x + 3.5} y={a.y + 1} className="fill-current text-[3px]">
            {a.name}
          </text>
          <text x={b.x + 3.5} y={b.y + 1} className="fill-current text-[3px]">
            {b.name}
          </text>
        </>
      ) : (
        error && (
          <text x="50" y="50" textAnchor="middle" className="fill-current text-[3px]">
            Campus map unavailable: {error}
          </text>
        )
      )}
    </svg>
  );
}
