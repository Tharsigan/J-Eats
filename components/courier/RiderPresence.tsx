"use client";

import { useEffect, useState } from "react";

import { isLive } from "@/lib/api/client";
import { clearPresence, getOnline, sendPresence } from "@/lib/api/courier";

const SEND_EVERY_MS = 30_000;

/**
 * Automatic rider assignment: while the rider is online, send their position every 30 seconds so
 * the nearest rider is offered new deliveries first. Renders nothing.
 *
 * Starts only when location permission is already granted, or right after the rider taps Online
 * (that tap is the go-ahead for the browser's permission prompt). Stops and forgets the position
 * when they go offline. Live mode only; the browser demo has no automatic assignment.
 */
export function RiderPresence() {
  const [online, setOnlineState] = useState(false);
  const [allowed, setAllowed] = useState(false);

  useEffect(() => {
    if (!isLive("courier")) return;
    let cancelled = false;
    void getOnline().then((v) => !cancelled && setOnlineState(v !== false)).catch(() => {});
    const perms = (navigator as Navigator & { permissions?: Permissions }).permissions;
    void perms?.query({ name: "geolocation" as PermissionName }).then((p) => {
      if (!cancelled && p.state === "granted") setAllowed(true);
    }).catch(() => {});
    const onToggle = (e: Event) => {
      const value = Boolean((e as CustomEvent<boolean>).detail);
      setOnlineState(value);
      if (value) setAllowed(true);
    };
    window.addEventListener("jeats:rider-online", onToggle);
    return () => {
      cancelled = true;
      window.removeEventListener("jeats:rider-online", onToggle);
    };
  }, []);

  useEffect(() => {
    if (!isLive("courier") || !online || !allowed) return;
    if (typeof navigator === "undefined" || !("geolocation" in navigator) || !window.isSecureContext) return;
    let last = 0;
    const watch = navigator.geolocation.watchPosition(
      (p) => {
        if (Date.now() - last < SEND_EVERY_MS) return;
        last = Date.now();
        void sendPresence({
          lat: p.coords.latitude,
          lng: p.coords.longitude,
          accuracy: Math.min(5000, p.coords.accuracy),
          t: Math.round(p.timestamp),
        }).catch(() => {});
      },
      (e) => {
        if (e.code === e.PERMISSION_DENIED) void clearPresence().catch(() => {});
      },
      { enableHighAccuracy: true, maximumAge: 15_000, timeout: 30_000 },
    );
    return () => navigator.geolocation.clearWatch(watch);
  }, [online, allowed]);

  return null;
}
