"use client";

import { CampusWorldMap } from "@/components/map/CampusWorldMap";
import { Button, buttonClass } from "@/components/ui/Button";
import { listVendors } from "@/lib/api/menu";
import { CAMPUS_PLACES, placeForName, placeForVendor } from "@/lib/campus-map/places";
import { useApi } from "@/lib/hooks/useApi";
import Link from "next/link";
import { useState } from "react";

/**
 * The illustrated campus map on the rider's active delivery, opened on the pickup canteen before
 * pickup and on the drop-off after it. Works without GPS: it only shows where the places are.
 */
export function DeliveryPlacesMap({ from, to, vendorId, picked }: { from: string; to: string; vendorId?: string; picked: boolean }) {
  const { data: vendors } = useApi(listVendors, [], 60_000);
  const pickup = placeForVendor(vendorId ?? vendors?.find((v) => v.name === from)?.id) ?? placeForName(from);
  const drop = placeForName(to);
  const target = picked ? (drop ?? pickup) : (pickup ?? drop);
  // The rider's own choice holds until the delivery moves on (picked up): then the map follows it.
  const [choice, setChoice] = useState<{ target?: string; id?: string }>();
  const selectedId = choice && choice.target === target?.id ? choice.id : target?.id;
  const setSelectedId = (id: string | undefined | ((cur?: string) => string | undefined)) =>
    setChoice({ target: target?.id, id: typeof id === "function" ? id(selectedId) : id });

  const selected = CAMPUS_PLACES.find((p) => p.id === selectedId);
  const vendor = selected?.vendorId ? vendors?.find((v) => v.id === selected.vendorId) : undefined;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-auto font-bold">Campus map</h2>
        {pickup && (
          <Button size="sm" variant={selectedId === pickup.id ? "primary" : "outline"} onClick={() => setSelectedId(pickup.id)}>
            Pickup · {pickup.name}
          </Button>
        )}
        {drop && drop.id !== pickup?.id && (
          <Button size="sm" variant={selectedId === drop.id ? "primary" : "outline"} onClick={() => setSelectedId(drop.id)}>
            Drop-off · {drop.name}
          </Button>
        )}
        <Link href={`/courier/map${selectedId ? `?place=${selectedId}` : ""}`} className={buttonClass({ size: "sm", variant: "ghost" })}>
          Full map →
        </Link>
      </div>
      {!drop && <p className="text-xs text-muted">&ldquo;{to}&rdquo; isn&apos;t a named place on the campus map. Use the customer&apos;s directions.</p>}
      <div className="relative h-80 overflow-hidden rounded-2xl border border-border sm:h-96">
        <CampusWorldMap
          places={CAMPUS_PLACES}
          focusSelected
          selectedId={selectedId}
          onSelect={(p) => setSelectedId((id) => (id === p.id ? undefined : p.id))}
        >
        </CampusWorldMap>
      </div>
      {selected && (
        <p className="text-sm">
          <span className="font-semibold">{selected.name}</span>
          {vendor && (
            <span className="text-muted">
              {" "}
              · {vendor.openNow ? "open now" : "closed"} · {vendor.opensAt ? `${vendor.opensAt} – ` : "closes "}
              {vendor.closesAt}
              {typeof vendor.queue === "number" ? ` · ${vendor.queue === 0 ? "no queue" : `${vendor.queue} in the queue`}` : ""}
              {vendor.location ? ` · ${vendor.location}` : ""}
            </span>
          )}
        </p>
      )}
    </div>
  );
}
