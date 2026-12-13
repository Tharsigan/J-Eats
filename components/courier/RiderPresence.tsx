"use client";

import { useEffect, useState } from "react";

import { isLive } from "@/lib/api/client";
import { clearPresence, getOnline, sendPresence } from "@/lib/api/courier";
import { fromGeoError, fromServerAnswer, setRiderLocation } from "@/lib/riderLocation";

const SEND_EVERY_MS = 30_000;

type Permission = "granted" | "denied" | "prompt" | "unknown";

/**
 * Automatic rider assignment: while the rider is online, send their position every 30 seconds so
 * the nearest rider is offered new deliveries first. Renders nothing; RiderLocationNote shows the
 * state (on, needs permission, blocked, no GPS fix, not used, too old).
 *
 * Starts when location permission is already granted, right after the rider taps Online, or when
 * they tap "Turn on location" (those taps are the go-ahead for the browser's permission prompt).
 * Stops and forgets the position when they go offline. Live mode only: the browser demo uses a
 * simulated position instead (lib/demo/dispatch.ts) and never asks for the real one.
 */
export function RiderPresence() {
  const [online, setOnlineState] = useState(false);
  const [permission, setPermission] = useState<Permission>("unknown");
  const [asked, setAsked] = useState(0);

  useEffect(() => {
    if (!isLive("courier")) return;
    let cancelled = false;
    let status: PermissionStatus | undefined;
    void getOnline().then((v) => !cancelled && setOnlineState(v !== false)).catch(() => {});
    const perms = (navigator as Navigator & { permissions?: Permissions }).permissions;
    void perms?.query({ name: "geolocation" as PermissionName }).then((p) => {
      if (cancelled) return;
      status = p;
      setPermission(p.state as Permission);
      // The rider may allow or block location in the browser's settings while the page is open.
      p.onchange = () => setPermission(p.state as Permission);
    }).catch(() => {});
    const onToggle = (e: Event) => {
      const value = Boolean((e as CustomEvent<boolean>).detail);
      setOnlineState(value);
      if (value) setAsked((n) => n + 1);
    };
    const onLocate = () => setAsked((n) => n + 1);
    window.addEventListener("jeats:rider-online", onToggle);
    window.addEventListener("jeats:rider-locate", onLocate);
    return () => {
      cancelled = true;
      if (status) status.onchange = null;
      window.removeEventListener("jeats:rider-online", onToggle);
      window.removeEventListener("jeats:rider-locate", onLocate);
    };
  }, []);

  useEffect(() => {
    if (!isLive("courier")) return;
    if (!online) {
      setRiderLocation({ kind: "off" });
      return;
    }
    if (typeof navigator === "undefined" || !("geolocation" in navigator) || !window.isSecureContext) {
      setRiderLocation({ kind: "unsupported" });
      return;
    }
    // Don't pop the browser's prompt by itself: wait for a tap unless location is already allowed.
    if (permission !== "granted" && asked === 0) {
      setRiderLocation(permission === "denied" ? { kind: "denied" } : { kind: "needs_permission" });
      return;
    }
    setRiderLocation({ kind: "waiting" });
    let last = 0;
    let stopped = false;
    const watch = navigator.geolocation.watchPosition(
      (p) => {
        if (Date.now() - last < SEND_EVERY_MS) return;
        last = Date.now();
        const accuracy = Math.min(5000, p.coords.accuracy);
        void sendPresence({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy, t: Math.round(p.timestamp) })
          .then((answer) => !stopped && setRiderLocation(fromServerAnswer(answer, accuracy, Date.now())))
          .catch(() => {
            // Network trouble: keep the last state; RiderLocationNote marks it stale after 2 minutes.
          });
      },
      (e) => {
        if (stopped) return;
        setRiderLocation(fromGeoError(e.code));
        if (e.code === e.PERMISSION_DENIED) void clearPresence().catch(() => {});
      },
      { enableHighAccuracy: true, maximumAge: 15_000, timeout: 30_000 },
    );
    return () => {
      stopped = true;
      navigator.geolocation.clearWatch(watch);
    };
  }, [online, permission, asked]);

  return null;
}
