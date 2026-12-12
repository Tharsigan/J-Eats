"use client";

import { Card } from "@/components/ui/Card";
import { ridersApproaching, trackingAvailable, type TrackingView } from "@/lib/api/tracking";
import { useApi } from "@/lib/hooks/useApi";

function line(v: TrackingView) {
  const who = v.rider?.name ?? "A rider";
  if (v.pickedUpAt || v.orderStatus === "out_for_delivery") return `${who} collected it`;
  if (v.stage === "at_pickup") return `${who} is at your counter`;
  if (v.gpsState === "live" || v.gpsState === "delayed") return `${who} is on the way${v.etaMinutes ? ` · about ${v.etaMinutes} min` : ""}`;
  if (v.gpsState === "lost") return `${who} accepted · location lost`;
  return `${who} accepted · not sharing location`;
}

/** Riders coming to this canteen's counter. Never shows where the food is going after pickup. */
export function RidersArriving() {
  const { data } = useApi(() => (trackingAvailable() ? ridersApproaching() : Promise.resolve([])), [], 15_000);
  const list = (data ?? []).filter((v) => !v.pickedUpAt);
  if (!trackingAvailable() || !list.length) return null;
  return (
    <Card className="mb-6">
      <h2 className="text-sm font-bold">Riders arriving</h2>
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
