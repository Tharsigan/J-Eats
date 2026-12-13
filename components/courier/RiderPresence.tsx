"use client";

import { useEffect, useState } from "react";

import { isLive } from "@/lib/api/client";
import { clearPresence, getOnline, sendPresence } from "@/lib/api/courier";
import { distanceM, forgetLocation, geoSupported, watchPrecise, type GeoFix } from "@/lib/geolocation";
import { FRESH_MS, fromServerAnswer, setRiderLocation } from "@/lib/riderLocation";

const SEND_EVERY_MS = 30_000;
/** Standing still, a new position adds nothing: send it this often instead (well inside FRESH_MS). */
const STILL_SEND_EVERY_MS = 60_000;
/** Moved less than this (or within the GPS's own error) counts as standing still. */
const STILL_M = 20;

type Permission = "granted" | "denied" | "prompt" | "unknown";

/**
 * Automatic rider assignment: while the rider is online, send their position every 30 seconds so
 * the nearest rider is offered new deliveries first. Renders nothing; RiderLocationNote shows the
 * state (on, needs permission, blocked, no GPS fix, not used, too old).
 *
 * Starts when location permission is already granted, right after the rider taps Online, or when
 * they tap "Turn on location" (those taps are the go-ahead for the browser's permission prompt).
 * Uses the app's shared GPS watch (lib/geolocation), the same one an active delivery uses, so the
 * phone never runs two. Standing still, it sends every 60 s instead of 30 s; a short GPS gap keeps
 * the last state (it turns "too old" after 2 minutes, as before).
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
      forgetLocation();
      return;
    }
    if (!geoSupported()) {
      setRiderLocation({ kind: "unsupported" });
      return;
    }
    // Don't pop the browser's prompt by itself: wait for a tap unless location is already allowed.
    if (permission !== "granted" && asked === 0) {
      setRiderLocation(permission === "denied" ? { kind: "denied" } : { kind: "needs_permission" });
      return;
    }
    setRiderLocation({ kind: "waiting" });
    let lastAt = 0;
    let lastSent: GeoFix | null = null;
    let used = false;
    let stopped = false;
    const unsubscribe = watchPrecise({
      onFix: (p) => {
        const now = Date.now();
        if (now - lastAt < SEND_EVERY_MS) return;
        const still =
          used && lastSent && distanceM(lastSent, p) < Math.max(STILL_M, p.accuracy) && p.accuracy >= lastSent.accuracy * 0.7;
        if (still && now - lastAt < STILL_SEND_EVERY_MS) return;
        lastAt = now;
        lastSent = p;
        const accuracy = Math.min(5000, p.accuracy);
        void sendPresence({ lat: p.lat, lng: p.lng, accuracy, t: p.t })
          .then((answer) => {
            if (stopped) return;
            used = answer.used;
            setRiderLocation(fromServerAnswer(answer, accuracy, Date.now()));
          })
          .catch(() => {
            // Network trouble: keep the last state (RiderLocationNote marks it stale after 2 minutes)
            // and try again in 10 s rather than waiting the full interval.
            if (!stopped) lastAt = Date.now() - SEND_EVERY_MS + 10_000;
          });
      },
      onError: (kind) => {
        if (stopped) return;
        // A short GPS gap after a good fix: keep the state; it turns "too old" by itself after FRESH_MS.
        if (kind === "timeout" && lastSent && Date.now() - lastAt < FRESH_MS) return;
        setRiderLocation(kind === "denied" ? { kind: "denied" } : { kind: "unavailable" });
        if (kind === "denied") {
          forgetLocation();
          void clearPresence().catch(() => {});
        }
      },
    });
    return () => {
      stopped = true;
      unsubscribe();
    };
  }, [online, permission, asked]);

  return null;
}
