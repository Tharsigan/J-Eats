"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { CampusWorldMap } from "@/components/map/CampusWorldMap";
import { PlacePanel } from "@/components/map/PlacePanel";
import { buttonClass } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { listJobs } from "@/lib/api/courier";
import { listVendors } from "@/lib/api/menu";
import { CAMPUS_PLACES, CATEGORY_COLOR, placeForName, placeForVendor, type CampusPlace } from "@/lib/campus-map/places";
import { useApi } from "@/lib/hooks/useApi";
import { useAuthStore } from "@/lib/stores/auth";
import { cn } from "@/lib/utils";
import { Bike, Clock, MapPin, Navigation, Users } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useMemo, useRef, useState } from "react";

/**
 * The rider's campus map: the same illustrated map and canteens customers see, with what a
 * rider needs on top: which canteens have open jobs, and where the active delivery's pickup and
 * drop-off are. `?place=<map place id>` opens on that place (links from the active delivery).
 */
export default function CourierMapPage() {
  return (
    <Suspense fallback={<Card className="text-sm text-muted">Loading campus map…</Card>}>
      <CourierMap />
    </Suspense>
  );
}

function CourierMap() {
  const params = useSearchParams();
  const user = useAuthStore((s) => s.user);
  const { data: vendors, error } = useApi(listVendors, [], 60_000);
  const { data: jobs } = useApi(listJobs);
  const [selectedId, setSelectedId] = useState<string | undefined>(() => params.get("place") ?? undefined);
  const mapRef = useRef<HTMLDivElement>(null);

  // Like the customer map: a canteen that is no longer listed on J-Eats is left off.
  const places = useMemo(
    () => CAMPUS_PLACES.filter((p) => p.category !== "canteen" || !vendors || vendors.some((v) => v.id === p.vendorId)),
    [vendors],
  );
  const canteens = places.filter((p) => p.category === "canteen");
  const selected = places.find((p) => p.id === selectedId);
  const vendor = selected?.vendorId ? vendors?.find((v) => v.id === selected.vendorId) : undefined;

  const vendorIdOf = useCallback(
    (job: { from: string; order?: { vendorId?: string } }) => job.order?.vendorId ?? vendors?.find((v) => v.name === job.from)?.id,
    [vendors],
  );
  const openJobs = (jobs ?? []).filter((j) => j.status === "open");
  const openAt = (vendorId?: string) => (vendorId ? openJobs.filter((j) => vendorIdOf(j) === vendorId).length : 0);

  const active = (jobs ?? []).find((j) => j.courierId === user?.id && (j.status === "accepted" || j.status === "picked"));
  const pickupPlace = active ? (placeForVendor(vendorIdOf(active)) ?? placeForName(active.from)) : undefined;
  const dropPlace = active ? placeForName(active.to) : undefined;

  const select = useCallback((p: CampusPlace) => setSelectedId((id) => (id === p.id ? undefined : p.id)), []);
  const close = useCallback(() => setSelectedId(undefined), []);
  const show = (id: string) => {
    setSelectedId(id);
    mapRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  };

  const jobsHere = openAt(vendor?.id);
  const canteenAction = (
    <div className="mt-4 space-y-2">
      <p className={cn("flex items-center gap-2 text-sm font-semibold", jobsHere ? "text-brand" : "text-muted")}>
        <Bike className="h-4 w-4" />
        {jobsHere ? `${jobsHere} open delivery job${jobsHere > 1 ? "s" : ""} from here` : "No open jobs from here right now"}
      </p>
      <Link href="/courier/jobs" className={buttonClass({ className: "w-full" })}>
        {jobsHere ? "See these jobs" : "See all delivery jobs"}
      </Link>
    </div>
  );

  return (
    <div className="space-y-6">
      <PageIntro
        crumb="Rider / Campus map"
        title="Know your way around campus."
        subtitle="Every canteen you pick up from and the buildings you deliver to. Tap a canteen to see its hours, queue and open jobs. Drag to move, scroll or pinch to zoom."
      />
      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">Canteen details could not be loaded: {error}</p>}

      {active && (
        <Card className="flex flex-wrap items-center gap-3">
          <Navigation className="h-5 w-5 text-brand" />
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold">
              Active delivery · {active.from} → {active.to}
            </p>
            <p className="text-xs text-muted">{active.status === "picked" ? "You have the food. Head to the drop-off." : "Head to the counter to collect it."}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {pickupPlace && (
              <button type="button" className={buttonClass({ size: "sm", variant: selectedId === pickupPlace.id ? "primary" : "outline" })} onClick={() => show(pickupPlace.id)}>
                Show pickup
              </button>
            )}
            {dropPlace && (
              <button type="button" className={buttonClass({ size: "sm", variant: selectedId === dropPlace.id ? "primary" : "outline" })} onClick={() => show(dropPlace.id)}>
                Show drop-off
              </button>
            )}
            <Link href="/courier/navigate" className={buttonClass({ size: "sm", variant: "soft" })}>
              Open active delivery
            </Link>
          </div>
        </Card>
      )}

      <div
        ref={mapRef}
        className="relative h-[64vh] min-h-[400px] overflow-hidden rounded-3xl border border-border shadow-[var(--shadow-raised)] sm:h-[min(78vh,760px)]"
      >
        <CampusWorldMap places={places} selectedId={selectedId} onSelect={select} focusSelected>
          {selected && <PlacePanel place={selected} vendor={vendor} onClose={close} action={canteenAction} />}
        </CampusWorldMap>
      </div>

      <section aria-label="Canteens">
        <h2 className="mb-3 flex items-center gap-2 font-display text-lg font-bold">
          <span className="h-2.5 w-2.5 rounded-full" style={{ background: CATEGORY_COLOR.canteen }} />
          Canteens you pick up from
        </h2>
        <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {canteens.map((p) => {
            const v = vendors?.find((x) => x.id === p.vendorId);
            const n = openAt(p.vendorId);
            return (
              <li key={p.id}>
                <article className="flex h-full overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow)]">
                  <div className="relative w-28 shrink-0 bg-surface-2">
                    {p.photo && <Image src={p.photo} alt="" fill unoptimized sizes="112px" className="object-cover" />}
                  </div>
                  <div className="min-w-0 flex-1 p-3">
                    <h3 className="truncate font-semibold">{v?.name ?? p.name}</h3>
                    {v ? (
                      <ul className="mt-1 space-y-0.5 text-xs text-muted">
                        <li className="flex items-center gap-1.5">
                          <Clock className="h-3.5 w-3.5 shrink-0" />
                          <span className={v.openNow ? "font-semibold text-brand" : ""}>{v.openNow ? "Open now" : "Closed"}</span>
                          <span className="truncate">· {v.opensAt ? `${v.opensAt} – ` : "closes "}{v.closesAt}</span>
                        </li>
                        {v.location && (
                          <li className="flex items-center gap-1.5">
                            <MapPin className="h-3.5 w-3.5 shrink-0" />
                            <span className="truncate">{v.location}</span>
                          </li>
                        )}
                        {typeof v.queue === "number" && (
                          <li className="flex items-center gap-1.5">
                            <Users className="h-3.5 w-3.5 shrink-0" />
                            {v.queue === 0 ? "No queue" : `${v.queue} in the queue`}
                          </li>
                        )}
                      </ul>
                    ) : (
                      <p className="mt-1 text-xs text-muted">Loading…</p>
                    )}
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <span className={cn("text-xs font-semibold", n ? "text-brand" : "text-muted")}>
                        {n ? `${n} open job${n > 1 ? "s" : ""}` : "No open jobs"}
                      </span>
                      <button type="button" onClick={() => show(p.id)} className="ml-auto text-xs font-semibold text-brand underline-offset-2 hover:underline">
                        Show on map
                      </button>
                    </div>
                  </div>
                </article>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}
