"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "../api/client";
import { sendFixes, type Fix, type GpsState, type Stage } from "../api/tracking";

export type SharingStatus =
  | "off"            // not sharing
  | "asking"         // waiting for the browser's permission prompt
  | "sharing"
  | "denied"         // the browser or the phone refused location
  | "unavailable"    // no GPS in this browser, or not on https
  | "error";

const MAX_QUEUE = 30;

function gpsSupported() {
  return typeof navigator !== "undefined" && "geolocation" in navigator && typeof window !== "undefined" && window.isSecureContext;
}

/**
 * Share the rider's position for one job while the page is open.
 *
 * * watchPosition with high accuracy; fixes are queued and sent in batches of up to
 *   10 every `intervalS` seconds (5 s moving, 15 s standing still).
 * * Offline or a failed send: the queue keeps the newest 30 fixes and retries.
 * * A screen wake lock keeps the phone awake where the browser allows it. Browsers
 *   stop GPS when the page is hidden; the page says so and the customer sees "delayed".
 * * Positions only feed the map: they never mark anything picked up or delivered.
 */
export function useGpsSharing(jobId: string | undefined, active: boolean, intervals = { moving: 5, idle: 15 }) {
  const [status, setStatus] = useState<SharingStatus>("asking");
  const [stopped, setStopped] = useState(false);
  const [lastSent, setLastSent] = useState<{ at: number; accepted: number; gpsState?: GpsState; stage?: Stage }>();
  const [accuracy, setAccuracy] = useState<number>();
  const [hidden, setHidden] = useState(false);
  const queue = useRef<Fix[]>([]);
  const latest = useRef<Fix | null>(null);
  const sending = useRef(false);
  const lastSendAt = useRef(0);

  const flush = useCallback(async () => {
    if (!jobId || sending.current || !queue.current.length) return;
    const moving = (latest.current?.speed ?? 0) > 0.7;
    const wait = (moving ? intervals.moving : intervals.idle) * 1000;
    if (Date.now() - lastSendAt.current < wait && queue.current.length < 10) return;
    sending.current = true;
    const batch = queue.current.slice(0, 10);
    try {
      const out = await sendFixes(jobId, batch);
      queue.current = queue.current.slice(batch.length);
      lastSendAt.current = Date.now();
      setLastSent({ at: Date.now(), accepted: out.accepted, gpsState: out.gpsState, stage: out.stage });
    } catch (err) {
      if (err instanceof ApiError && (err.status === 404 || err.status === 409)) {
        queue.current = []; // the job or session is no longer mine: stop sending
        setStopped(true);
      } else if (err instanceof ApiError && err.status === 400) {
        queue.current = queue.current.slice(batch.length); // a malformed batch would fail forever
      }
      lastSendAt.current = Date.now();
    } finally {
      sending.current = false;
    }
  }, [jobId, intervals.moving, intervals.idle]);

  useEffect(() => {
    if (!active || !jobId || !gpsSupported()) return;
    const watch = navigator.geolocation.watchPosition(
      (p) => {
        setStatus("sharing");
        setAccuracy(Math.round(p.coords.accuracy));
        const fix: Fix = {
          lat: p.coords.latitude,
          lng: p.coords.longitude,
          accuracy: Math.min(5000, p.coords.accuracy),
          t: Math.round(p.timestamp),
          heading: p.coords.heading ?? null,
          speed: p.coords.speed ?? null,
        };
        latest.current = fix;
        queue.current = [...queue.current, fix].slice(-MAX_QUEUE);
        void flush();
      },
      (e) => setStatus(e.code === e.PERMISSION_DENIED ? "denied" : "error"),
      { enableHighAccuracy: true, maximumAge: 2000, timeout: 20000 },
    );
    const timer = window.setInterval(() => void flush(), 2000);

    let lock: { release: () => Promise<void> } | null = null;
    const wake = async () => {
      try {
        const nav = navigator as Navigator & { wakeLock?: { request: (t: "screen") => Promise<{ release: () => Promise<void> }> } };
        lock = (await nav.wakeLock?.request("screen")) ?? null;
      } catch {
        lock = null; // not allowed (battery saver, iOS < 16.4): sharing still works while the screen is on
      }
    };
    void wake();
    const onVisibility = () => {
      setHidden(document.visibilityState === "hidden");
      if (document.visibilityState === "visible") void wake();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      navigator.geolocation.clearWatch(watch);
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
      void lock?.release().catch(() => {});
      queue.current = [];
      setStatus("asking"); // the next start waits for the browser again
      setStopped(false);
    };
  }, [active, jobId, flush]);

  const shown: SharingStatus = !active || !jobId || stopped ? "off" : !gpsSupported() ? "unavailable" : status;
  return { status: shown, lastSent, accuracy, hidden };
}
