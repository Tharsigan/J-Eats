"use client";

import { TrackingMap } from "./TrackingMap";
import { buttonClass } from "@/components/ui/Button";
import { useApi } from "@/lib/hooks/useApi";
import { getCampusGeo, trackingAvailable, vendorMapPoint } from "@/lib/api/tracking";
import type { Order } from "@/lib/types";
import Link from "next/link";

/**
 * The campus map on the tracking page when there is no rider to follow: pickup orders, and
 * delivery orders in the browser demo. It is the same MapLibre campus map as live delivery
 * tracking. The canteen pin uses its verified point, else its spot on the campus map (marked ≈).
 */
export function CampusOrderMap({ order }: { order: Order }) {
  const { data: geo, error } = useApi(getCampusGeo, [], 300_000);
  const delivery = order.fulfillment === "delivery";
  const pickup = vendorMapPoint(geo, order.vendorId);
  const dropoff = delivery && order.dropoff ? { lat: order.dropoff.lat, lng: order.dropoff.lng, name: order.destination } : null;

  return (
    <div className="space-y-3">
      {error ? (
        <p className="grid h-72 place-items-center rounded-2xl bg-surface-2 p-4 text-center text-sm text-muted">{error}</p>
      ) : (
        <TrackingMap className="h-72" geo={geo} pickup={pickup} dropoff={dropoff} follow={delivery ? "all" : "pickup"} focusVendorId={order.vendorId} />
      )}
      {geo && (
        <ul className="space-y-1 text-xs text-muted">
          {pickup ? (
            <li>{order.vendorName} counter{pickup.approximate ? " (≈ placed from the campus map)" : ""}</li>
          ) : (
            !delivery && <li>{order.vendorName}&apos;s spot on the map isn&apos;t verified yet, so it has no pin.</li>
          )}
          {delivery && (dropoff ? <li>⌂ Your drop-off: {order.destination}</li> : <li>Your drop-off &ldquo;{order.destination}&rdquo; has no map position yet.</li>)}
          {delivery && !trackingAvailable() && <li>Live rider tracking needs the J Eats server, so this demo shows the campus only.</li>}
        </ul>
      )}
      <Link href="/customer/map" className={buttonClass({ variant: "soft", size: "sm" })}>Open illustrated campus map</Link>
    </div>
  );
}
