"use client";

import { TrackingMap } from "./TrackingMap";
import { getCampusGeo, getRiderTracking } from "@/lib/api/tracking";
import { useApi } from "@/lib/hooks/useApi";
import { useLiveOrder } from "@/lib/hooks/useLiveOrder";
import { legTarget } from "@/lib/tracking/mapModel";
import { DEMO_WALK_MPS } from "@/lib/demo/gpsSim";

/**
 * Browser demo only: the rider's own trip on the live map, from the simulated GPS (lib/demo/gpsSim.ts).
 * It reads the demo data only and never shares a location with anyone.
 */
export function SimulatedRiderMap({ jobId, orderId, vendorId }: { jobId: string; orderId: string; vendorId?: string }) {
  const { data: geo } = useApi(getCampusGeo, [], 300_000);
  const live = useLiveOrder(orderId, () => getRiderTracking(jobId), false);
  const v = live.view;
  const pickedUp = !!v?.pickedUpAt;
  const pickup = v?.pickup?.lat != null && v.pickup.lng != null ? { lat: v.pickup.lat, lng: v.pickup.lng, name: v.pickup.name } : null;
  const dropoff = v?.dropoff?.lat != null && v.dropoff.lng != null ? { lat: v.dropoff.lat, lng: v.dropoff.lng, name: v.dropoff.name } : null;
  const where =
    v?.stage === "at_pickup" ? "You're at the counter." :
    v?.stage === "at_dropoff" ? "You're at the drop-off." :
    v?.remainingM != null ? `${v.remainingM} m to ${pickedUp ? "the drop-off" : "the counter"} · about ${Math.max(1, Math.ceil(v.remainingM / (DEMO_WALK_MPS * 60)))} min walking.` :
    "Loading the campus map…";
  return (
    <div className="space-y-3">
      <p className="note-warn rounded-xl px-3 py-2 text-sm" role="status">
        {where} <span className="text-xs font-semibold">Simulated GPS (browser demo): not your real location, never sent to J Eats.</span>
      </p>
      <TrackingMap
        className="h-80 sm:h-96"
        geo={geo}
        rider={v?.riderPosition}
        riderLabel="You (simulated)"
        pickup={pickedUp ? null : pickup}
        dropoff={dropoff}
        route={v?.route?.coordinates}
        routeApproximate={v?.route?.approximate}
        nextRoute={pickedUp ? null : v?.nextRoute?.coordinates}
        follow={v?.riderPosition ? legTarget(v.stage, pickedUp) : "all"}
        focusVendorId={vendorId}
      />
    </div>
  );
}
