"use client";

import { LocationPicker, type PickedLocation } from "./LocationPicker";
import { OrderChat } from "./OrderChat";
import { TrackingMap } from "./TrackingMap";
import { TripSteps } from "./TripSteps";
import { legTarget } from "@/lib/tracking/mapModel";
import { Button } from "@/components/ui/Button";
import {
  changeDropoff,
  getCampusGeo,
  vendorMapPoint,
  getOrderTracking,
  getRiderContact,
  shareMyLocation,
  stopMyLocation,
  type TrackingView,
} from "@/lib/api/tracking";
import { GeoError, geoSupported, requestFix } from "@/lib/geolocation";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { useLiveOrder } from "@/lib/hooks/useLiveOrder";
import type { Order } from "@/lib/types";
import { useState } from "react";

const BEFORE_PICKUP = ["placed", "accepted", "preparing", "ready"];

export function gpsBanner(v: TrackingView | undefined, order: Order): { text: string; tone: "ok" | "warn" | "muted" } {
  if (!v) return { text: "Connecting to live tracking…", tone: "muted" };
  if (order.status === "delivered") return { text: "Delivered. Live tracking has ended.", tone: "ok" };
  if (order.status === "cancelled") return { text: "This order was cancelled.", tone: "muted" };
  const eta = v.etaMinutes ? ` · about ${v.etaMinutes} min` : "";
  if (v.batch && !v.batch.nextIsYours && v.batch.deliveriesBefore > 0 && v.stage !== "at_dropoff") {
    // Several orders on one trip: say how many stops come first, never where they are.
    const n = v.batch.deliveriesBefore;
    return {
      text: `${v.rider?.name ?? "Your rider"} is finishing ${n} other deliver${n === 1 ? "y" : "ies"} before yours${eta}. Their position shows again when they head to you.`,
      tone: "muted",
    };
  }
  switch (v.gpsState) {
    case "no_rider":
      return { text: "Looking for a rider. You'll see them here once one accepts.", tone: "muted" };
    case "not_started":
      return { text: `${v.rider?.name ?? "Your rider"} accepted. Their live location appears when they start sharing.`, tone: "muted" };
    case "approaching_campus":
      return { text: `${v.rider?.name ?? "Your rider"} is on the way to campus${eta}.`, tone: "muted" };
    case "paused":
      return { text: `${v.rider?.name ?? "Your rider"} paused location sharing. Status updates continue.`, tone: "warn" };
    case "lost":
      return { text: `We've lost your rider's signal${v.lastSeenNear ? `. Last seen near ${v.lastSeenNear}` : ""}. Try the chat or call.`, tone: "warn" };
    case "delayed":
      return { text: `Location delayed. Showing the last known position${eta}.`, tone: "warn" };
    case "ended":
      return { text: "Live tracking has ended.", tone: "muted" };
    default:
      if (v.stage === "at_pickup") return { text: `${v.rider?.name ?? "Your rider"} is at the counter.`, tone: "ok" };
      if (v.stage === "at_dropoff") return { text: `${v.rider?.name ?? "Your rider"} has arrived at your drop-off point.`, tone: "ok" };
      if (v.stage === "to_dropoff") return { text: `${v.rider?.name ?? "Your rider"} is bringing your food${eta}.`, tone: "ok" };
      return { text: `${v.rider?.name ?? "Your rider"} is heading to the counter${eta}.`, tone: "ok" };
  }
}

/** The live part of the customer's tracking page: map, ETA, call, chat, share my location. */
export function CustomerLiveTracking({ order }: { order: Order }) {
  const { data: geo } = useApi(getCampusGeo, [], 300_000);
  const live = useLiveOrder(order.id, () => getOrderTracking(order.id));
  const { busy, error, message, run } = useAction();
  const [phone, setPhone] = useState<string>();
  const v = live.view;
  const banner = gpsBanner(v, order);
  const sharingUntil = v?.myLocationShare?.until;
  const canChangeDrop = BEFORE_PICKUP.includes(order.status);
  const [editingDrop, setEditingDrop] = useState(false);
  const [newDrop, setNewDrop] = useState<PickedLocation | null>(null);
  const pickedUp = !!v?.pickedUpAt || order.status === "out_for_delivery" || order.status === "delivered";
  const leg = legTarget(v?.stage, pickedUp);
  // The server's canteen point, else the canteen's spot on the campus map shipped with the site.
  const pickup = v?.pickup?.lat != null && v.pickup.lng != null ? { lat: v.pickup.lat, lng: v.pickup.lng, name: v.pickup.name } : vendorMapPoint(geo, order.vendorId);
  const dropoff = v?.dropoff?.lat != null && v.dropoff.lng != null ? { lat: v.dropoff.lat, lng: v.dropoff.lng, name: v.dropoff.name ?? order.destination } : null;

  async function call() {
    const c = await run("call", () => getRiderContact(order.id));
    if (c) {
      setPhone(c.phone);
      window.location.href = c.tel;
    }
  }

  function share(minutes: 5 | 15 | 30) {
    if (!geoSupported()) return;
    // A precise position (one taken in the last 10 s, e.g. while choosing the drop-off, is reused).
    requestFix(true, { timeoutMs: 15000, maximumAgeMs: 10_000 }).then(
      (p) =>
        void run("share", () => shareMyLocation(order.id, { lat: p.lat, lng: p.lng, accuracy: p.accuracy, minutes }), `Your rider can see where you are for ${minutes} minutes.`).then(
          () => void live.reload(),
        ),
      (e: unknown) =>
        void run("share", () =>
          Promise.reject(
            new Error(
              e instanceof GeoError && e.kind !== "denied"
                ? "Unable to retrieve your location right now. Try again in a moment."
                : "Location is off for this site. Allow it in your browser settings.",
            ),
          ),
        ),
    );
  }

  return (
    <div className="space-y-3">
      <TripSteps orderStatus={order.status} stage={v?.stage} hasRider={!!v?.rider} pickedUp={pickedUp} />
      <p className={`${banner.tone === "ok" ? "note-ok" : banner.tone === "warn" ? "note-warn" : "bg-surface-2"} rounded-xl px-3 py-2 text-sm`} role="status">
        {banner.text}
        {live.connection === "polling" && <span className="ml-1 text-xs opacity-70">(reconnecting)</span>}
        {v?.simulated && <span className="ml-1 text-xs font-semibold">· Simulated GPS (browser demo)</span>}
      </p>
      <TrackingMap
        className="h-80 sm:h-96"
        geo={geo}
        rider={v?.riderPosition}
        riderLabel={`${v?.rider?.name.split(" ")[0] ?? v?.rider?.initials ?? ""}${v?.simulated ? " (simulated)" : ""}` || undefined}
        // Before pickup both pins show, so you see the canteen the rider is heading to and then your spot.
        pickup={pickedUp ? null : pickup}
        dropoff={dropoff}
        route={v?.route?.coordinates}
        routeApproximate={v?.route?.approximate}
        nextRoute={pickedUp ? null : v?.nextRoute?.coordinates}
        follow={v?.riderPosition ? leg : "all"}
        focusVendorId={order.vendorId}
      />
      {v && !v.dropoff?.lat && order.status !== "delivered" && (
        <p className="text-xs text-muted">
          Your drop-off &ldquo;{order.destination}&rdquo; has no verified map position yet, so the map shows the rider but no route.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {v?.canCall && (
          <Button size="sm" onClick={() => void call()} disabled={busy === "call"}>
            {busy === "call" ? "Getting number…" : phone ? `Call ${phone}` : `Call ${v.rider?.name ?? "rider"}`}
          </Button>
        )}
        {v?.canCall &&
          (sharingUntil ? (
            <Button size="sm" variant="outline" onClick={() => void run("share", () => stopMyLocation(order.id), "Stopped sharing your location.").then(() => void live.reload())}>
              Stop sharing my location
            </Button>
          ) : (
            <span className="flex items-center gap-1 text-xs">
              Share my location with the rider for
              {([5, 15, 30] as const).map((m) => (
                <Button key={m} size="sm" variant="soft" disabled={busy === "share"} onClick={() => share(m)}>
                  {m} min
                </Button>
              ))}
            </span>
          ))}
      </div>
      {canChangeDrop && !v?.simulated &&
        (editingDrop ? (
          <div className="space-y-2 rounded-xl border border-border p-3">
            <p className="text-sm font-semibold">Change the delivery spot</p>
            <LocationPicker initialMode="map" onChange={setNewDrop} />
            <div className="flex gap-2">
              <Button
                size="sm"
                disabled={!newDrop || busy === "drop"}
                onClick={() =>
                  void run("drop", () => changeDropoff(order.id, newDrop!.choice), "Delivery spot changed. Your rider has been told.").then((r) => {
                    if (r) {
                      setEditingDrop(false);
                      void live.reload();
                    }
                  })
                }
              >
                {busy === "drop" ? "Saving…" : "Use this spot"}
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setEditingDrop(false)}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <Button size="sm" variant="outline" onClick={() => setEditingDrop(true)}>
            Change delivery spot
          </Button>
        ))}
      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      {(live.conversation || v?.canCall) && (
        <div>
          <h3 className="mb-2 text-sm font-bold">Chat with {v?.rider?.name ?? "your rider"}</h3>
          <OrderChat
            orderId={order.id}
            messages={live.messages}
            conversation={live.conversation}
            otherLastReadId={live.otherLastReadId}
            onSent={live.addMessage}
            otherName={v?.rider?.name ?? "your rider"}
          />
        </div>
      )}
      {v?.simulated ? (
        <p className="text-[11px] text-muted">
          Browser demo: the rider&apos;s position is simulated along campus paths from this order&apos;s times. It is not a real GPS
          fix and is never sent to J Eats. With the J Eats server you see the rider&apos;s real location instead.
        </p>
      ) : (
      <p className="text-[11px] text-muted">
        Positions show only on campus and only while fresh. Your rider&apos;s location is never used to mark the order delivered:
        only your handover code does that.
      </p>
      )}
    </div>
  );
}
