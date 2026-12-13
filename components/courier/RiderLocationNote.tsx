"use client";

import { useEffect, useState, useSyncExternalStore } from "react";

import { Button } from "@/components/ui/Button";
import { isLive } from "@/lib/api/client";
import {
  getRiderLocation,
  getServerRiderLocation,
  subscribeRiderLocation,
  withFreshness,
  type RiderLocationState,
} from "@/lib/riderLocation";

const WHY_NOT: Record<string, string> = {
  low_accuracy: "your GPS is too inaccurate right now",
  outside_campus: "you're outside campus",
  offline: "you're offline",
};

function text(s: RiderLocationState): { tone: "ok" | "warn"; body: string; ask?: boolean } | null {
  switch (s.kind) {
    case "off":
      return null;
    case "unsupported":
      return { tone: "warn", body: "This browser can't share your location (it needs a secure https page). You still get jobs from the open board, but not offers for nearby deliveries." };
    case "needs_permission":
      return { tone: "warn", body: "Turn on location to get delivery offers near you first. It's used only while you're online and never shown to customers.", ask: true };
    case "denied":
      return { tone: "warn", body: "Location is blocked for this site, so you won't get offers for nearby deliveries. You still see jobs on the open board. Allow location in your browser's site settings, then tap Try again.", ask: true };
    case "unavailable":
      return { tone: "warn", body: "Can't get a GPS fix right now. Move to open sky or check that location is on. You still see jobs on the open board." };
    case "waiting":
      return { tone: "warn", body: "Getting your location…" };
    case "sharing":
      return { tone: "ok", body: `Location on (±${Math.round(s.accuracyM)} m). You get offers for nearby deliveries first. Customers never see this.` };
    case "not_used":
      return { tone: "warn", body: `Your location wasn't used because ${WHY_NOT[s.reason] ?? "it couldn't be checked"}. You still see jobs on the open board.` };
    case "stale":
      return { tone: "warn", body: "Your last location is more than 2 minutes old, so automatic offers are paused until it updates. You still see jobs on the open board.", ask: true };
  }
}

/** One line on the rider dashboard: is the rider's location on, and if not, why and what to do. Live mode only. */
export function RiderLocationNote() {
  const raw = useSyncExternalStore(subscribeRiderLocation, getRiderLocation, getServerRiderLocation);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 15_000);
    return () => window.clearInterval(t);
  }, []);
  if (!isLive("courier")) return null;
  const msg = text(withFreshness(raw, now));
  if (!msg) return null;
  return (
    <p className={`${msg.tone === "ok" ? "note-ok" : "note-warn"} mb-4 flex flex-wrap items-center gap-2 rounded-xl px-3 py-2 text-sm`} role="status">
      <span>{msg.body}</span>
      {msg.ask && (
        <Button size="sm" variant="outline" onClick={() => window.dispatchEvent(new Event("jeats:rider-locate"))}>
          {raw.kind === "needs_permission" ? "Turn on location" : "Try again"}
        </Button>
      )}
    </p>
  );
}
