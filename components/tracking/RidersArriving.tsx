"use client";

import { TrackingMap } from "./TrackingMap";
import { Card } from "@/components/ui/Card";
import { getCampusGeo, liveMapAvailable, ridersApproaching, type TrackingView } from "@/lib/api/tracking";
import { useApi } from "@/lib/hooks/useApi";

function line(v: TrackingView) {
  const who = v.rider?.name ?? "A rider";
  if (v.pickedUpAt || v.orderStatus === "out_for_delivery") return `${who} collected it`;
  if (v.stage === "at_pickup") return `${who} is at your counter`;
  if (v.gpsState === "live" || v.gpsState === "delayed") return `${who} is on the way${v.etaMinutes ? ` · about ${v.etaMinutes} min` : ""}`;
  if (v.gpsState === "paused") return `${who} accepted · location hidden`;
  if (v.gpsState === "lost") return `${who} accepted · location lost`;
  return `${who} accepted · not sharing location`;
}

/**
 * Riders coming to this canteen's counter, on the live map and as a list. The server sends a
 * rider's position only on their way to this counter, never the destination or anything after pickup.
 */
export function RidersArriving() {
  const live = liveMapAvailable();
  const { data } = useApi(() => (live ? ridersApproaching() : Promise.resolve([])), [], 10_000);
  const list = (data ?? []).filter((v) => !v.pickedUpAt);
  const { data: geo } = useApi(() => (live && list.length ? getCampusGeo() : Promise.resolve(undefined)), [live && list.length > 0], 300_000);
  if (!live || !list.length) return null;
  const counter = list.find((v) => v.pickup?.lat != null)?.pickup;
  const riders = list
    .filter((v) => v.riderPosition)
    .map((v) => ({ ...v.riderPosition!, id: v.orderId, label: `${v.rider?.name.split(" ")[0] ?? "Rider"} · ${v.orderId}` }));
  return (
    <Card className="mb-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-bold">Riders arriving</h2>
        <span className="text-xs text-muted">{riders.length ? `${riders.length} on the map` : "No rider is sharing their location right now"}
          {list.some((v) => v.simulated) ? " · simulated GPS (browser demo)" : ""}</span>
      </div>
      {geo && (
        <TrackingMap
          className="mt-3 h-64 sm:h-72"
          geo={geo}
          riders={riders}
          pickup={counter?.lat != null && counter.lng != null ? { lat: counter.lat, lng: counter.lng, name: counter.name } : null}
          follow={riders.length ? "all" : "pickup"}
        />
      )}
      <ul className="mt-2 divide-y divide-border text-sm">
        {list.map((v) => (
          <li key={v.orderId} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span className="font-semibold">{v.orderId}</span>
            <span className={v.stage === "at_pickup" ? "font-semibold text-brand" : "text-muted"}>{line(v)}</span>
            <span className="text-xs text-muted">{v.items ?? 0} item(s){v.orderStatus !== "ready" ? " · not marked ready yet" : ""}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}
