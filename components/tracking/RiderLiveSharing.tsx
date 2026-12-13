"use client";

import { OrderChat } from "./OrderChat";
import { TrackingMap } from "./TrackingMap";
import { TripSteps } from "./TripSteps";
import { legTarget } from "@/lib/tracking/mapModel";
import { Button } from "@/components/ui/Button";
import {
  getCampusGeo,
  vendorMapPoint,
  getRiderTracking,
  markArrived,
  releaseJob,
  setTrackingState,
  startTracking,
} from "@/lib/api/tracking";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { useGpsSharing } from "@/lib/hooks/useGpsSharing";
import { requestFix } from "@/lib/geolocation";
import { useLiveOrder } from "@/lib/hooks/useLiveOrder";
import { useState } from "react";

const CONSENT_KEY = "jeats.trackingConsent";
const VEHICLES = [
  ["walk", "Walking"],
  ["bicycle", "Bicycle"],
  ["motorbike", "Motorbike"],
  ["other", "Other"],
] as const;

/**
 * The rider's live part of the active delivery page: consent, GPS sharing, the route,
 * arrival buttons, release before pickup, and the chat with the customer.
 * Sharing is optional (decision D-1): the delivery works the same without it.
 */
export function RiderLiveSharing({
  jobId,
  orderId,
  picked,
  onReleased,
  vendorId,
}: {
  jobId: string;
  orderId: string;
  picked: boolean;
  onReleased: () => void;
  vendorId?: string;
}) {
  const { data: geo } = useApi(getCampusGeo, [], 300_000);
  const live = useLiveOrder(orderId, () => getRiderTracking(jobId));
  const v = live.view;
  const { busy, error, message, run } = useAction();
  // The page renders this only on the client, after the active job has loaded.
  const [agreed, setAgreed] = useState<string | null>(() => (typeof window === "undefined" ? null : window.localStorage.getItem(CONSENT_KEY)));
  const [vehicle, setVehicle] = useState<string>("walk");
  const [confirmRelease, setConfirmRelease] = useState(false);

  const consentVersion = v?.settings?.consentVersion ?? "";
  const sharing = v?.status === "active";
  const gps = useGpsSharing(jobId, sharing, {
    moving: v?.settings?.intervalMovingS ?? 5,
    idle: v?.settings?.intervalIdleS ?? 15,
  });

  async function start() {
    const out = await run("start", () => startTracking(jobId, consentVersion, vehicle));
    if (out) {
      window.localStorage.setItem(CONSENT_KEY, consentVersion);
      setAgreed(consentVersion);
      live.reload();
    }
  }

  const arrived = (label: string) => {
    // A precise fix only (the live watch's latest when it is seconds old): an approximate position is
    // never sent as proof of arrival. No fix: the server decides without one, as before.
    requestFix(true, { timeoutMs: 8000, maximumAgeMs: 5000 }).then(
      (p) => void run("arrive", () => markArrived(jobId, { lat: p.lat, lng: p.lng, accuracy: p.accuracy }), label).then(() => live.reload()),
      () => void run("arrive", () => markArrived(jobId), label).then(() => live.reload()),
    );
  };

  const needsConsent = !sharing && agreed !== consentVersion;
  const stage = v?.stage;
  // First the canteen, then the customer: the map only shows the stop you're heading to now.
  const leg = legTarget(stage, picked);
  // The server's canteen point, else the canteen's spot on the campus map shipped with the site.
  const pickup = v?.pickup?.lat != null && v.pickup.lng != null ? { lat: v.pickup.lat, lng: v.pickup.lng, name: v.pickup.name } : vendorMapPoint(geo, vendorId);
  const dropoff = v?.dropoff?.lat != null && v.dropoff.lng != null ? { lat: v.dropoff.lat, lng: v.dropoff.lng, name: v.dropoff.name } : null;
  const stop = leg === "pickup" ? v?.pickup?.name : v?.dropoff?.name;

  return (
    <div className="space-y-3">
      {v && (
        <div className="flex items-center gap-3 rounded-xl bg-neutral-950 px-4 py-3 text-white dark:bg-white dark:text-neutral-950">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-white/15 text-sm font-bold dark:bg-neutral-950/10">{leg === "pickup" ? "1" : "2"}</span>
          <span className="min-w-0">
            <span className="block text-[11px] font-semibold uppercase tracking-wider opacity-60">
              {leg === "pickup" ? (stage === "at_pickup" ? "At the canteen" : "Pick up from") : stage === "at_dropoff" ? "Arrived at" : "Deliver to"}
            </span>
            <span className="block truncate text-base font-bold">{stop ?? (leg === "pickup" ? "the canteen" : "the customer")}</span>
          </span>
          {v.remainingM != null && (stage === "to_pickup" || stage === "to_dropoff") ? (
            <span className="ml-auto shrink-0 text-right text-sm font-bold">
              {v.remainingM >= 1000 ? `${(v.remainingM / 1000).toFixed(1)} km` : `${Math.round(v.remainingM)} m`}
            </span>
          ) : null}
        </div>
      )}
      {v && <TripSteps orderStatus={v.orderStatus} stage={stage} hasRider pickedUp={picked} />}
      {!sharing ? (
        <div className="space-y-2 rounded-xl bg-surface-2 p-3 text-sm">
          <p className="font-semibold">Share your live location for this delivery?</p>
          {needsConsent && (
            <ul className="list-disc space-y-1 pl-5 text-xs text-muted">
              <li>Only this order&apos;s customer sees you, and only while you&apos;re on campus. The canteen sees you only on your way to its counter.</li>
              <li>Sharing runs only while this page is open, and stops by itself when the order is delivered or cancelled.</li>
              <li>Your exact positions are deleted after 7 days. Your location never decides pay, delivery or ratings.</li>
              <li>It&apos;s optional: you can deliver without it, and pause or stop any time.</li>
            </ul>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <select className="field w-36" value={vehicle} onChange={(e) => setVehicle(e.target.value)} aria-label="How you travel">
              {VEHICLES.map(([k, l]) => (
                <option key={k} value={k}>
                  {l}
                </option>
              ))}
            </select>
            <Button size="sm" onClick={() => void start()} disabled={busy === "start" || !consentVersion}>
              {busy === "start" ? "Starting…" : needsConsent ? "I agree, share my location" : v?.status === "paused" ? "Resume sharing" : "Share my location"}
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2 rounded-xl bg-surface-2 p-3 text-sm" role="status">
          <span className={`h-2.5 w-2.5 rounded-full ${gps.status === "sharing" ? "bg-emerald-500" : "bg-amber-500"}`} />
          <span className="font-semibold">
            {gps.status === "sharing"
              ? `Sharing location${gps.accuracy ? ` · ±${gps.accuracy} m` : ""}`
              : gps.status === "asking"
                ? "Waiting for location permission…"
                : gps.status === "denied"
                  ? "Location is blocked. Allow it for this site in your browser settings."
                  : gps.status === "unavailable"
                    ? "This browser can't share location (it needs https)."
                    : "Looking for GPS…"}
          </span>
          {gps.hidden && <span className="text-xs text-muted">Keep this page open: phones pause GPS for background tabs.</span>}
          <span className="ml-auto flex gap-1">
            <Button size="sm" variant="soft" onClick={() => void run("pause", () => setTrackingState(jobId, "paused")).then(() => live.reload())}>
              Pause
            </Button>
            <Button size="sm" variant="ghost" onClick={() => void run("stop", () => setTrackingState(jobId, "stopped")).then(() => live.reload())}>
              Stop
            </Button>
          </span>
        </div>
      )}

      <TrackingMap
        className="h-80 sm:h-96"
        geo={geo}
        rider={v?.riderPosition}
        riderLabel="You"
        pickup={picked ? null : pickup}
        dropoff={dropoff}
        customer={v?.customerShared ?? null}
        route={v?.route?.coordinates}
        routeApproximate={v?.route?.approximate}
        nextRoute={picked ? null : v?.nextRoute?.coordinates}
        follow={leg}
        focusVendorId={vendorId}
      />
      {v && !v.routeAvailable && (
        <p className="text-xs text-muted">
          {(leg === "pickup" ? v.pickup?.lat : v.dropoff?.lat) == null
            ? `No route yet: ${leg === "pickup" ? "this canteen" : "this drop-off"} has no map position. Use the written directions.`
            : sharing
              ? "Your route appears after your first GPS fix on campus."
              : "Share your location to get a route from where you are."}
        </p>
      )}
      {v?.dropoff?.note && <p className="text-sm">Customer&apos;s note for the drop-off: <span className="font-semibold">{v.dropoff.note}</span></p>}
      {v?.customerShared && <p className="text-xs text-muted">The customer is sharing their location with you (blue dot).</p>}

      <div className="flex flex-wrap gap-2">
        {!picked && stage !== "at_pickup" && (
          <Button size="sm" variant="outline" disabled={busy === "arrive"} onClick={() => arrived("The counter knows you're here.")}>
            I&apos;m at the counter
          </Button>
        )}
        {picked && stage !== "at_dropoff" && (
          <Button size="sm" variant="outline" disabled={busy === "arrive"} onClick={() => arrived("The customer knows you've arrived.")}>
            I&apos;ve arrived
          </Button>
        )}
        {!picked &&
          (confirmRelease ? (
            <span className="flex items-center gap-2 text-xs">
              Give this job back to other riders?
              <Button size="sm" variant="outline" onClick={() => void run("release", () => releaseJob(jobId)).then((r) => r && onReleased())}>
                Yes, release it
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirmRelease(false)}>
                Keep it
              </Button>
            </span>
          ) : (
            <Button size="sm" variant="ghost" onClick={() => setConfirmRelease(true)}>
              Can&apos;t do this job
            </Button>
          ))}
      </div>
      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}

      <div>
        <h3 className="mb-2 text-sm font-bold">Chat with the customer</h3>
        <OrderChat
          orderId={orderId}
          messages={live.messages}
          conversation={live.conversation}
          otherLastReadId={live.otherLastReadId}
          onSent={live.addMessage}
          otherName="the customer"
        />
      </div>
    </div>
  );
}
