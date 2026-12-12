"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { CampusWorldMap } from "@/components/map/CampusWorldMap";
import { PlacePanel } from "@/components/map/PlacePanel";
import { CAMPUS_PLACES, CATEGORY_COLOR, storeHref, type CampusPlace } from "@/lib/campus-map/places";
import { listVendors } from "@/lib/api/menu";
import { useApi } from "@/lib/hooks/useApi";
import { ChevronRight, Store } from "lucide-react";
import Link from "next/link";
import { useCallback, useMemo, useState } from "react";

/**
 * Customer campus map: the university's own map, illustrated with canteen, building and hostel
 * stickers. A normal map only; live order tracking is a separate page (/customer/track).
 */
export default function MapPage() {
  const { data: vendors, error } = useApi(listVendors, [], 60_000);
  const [selectedId, setSelectedId] = useState<string>();

  // Canteens come from the vendors API: one that is not listed there (retired) is left off the map.
  const places = useMemo(
    () => CAMPUS_PLACES.filter((p) => p.category !== "canteen" || !vendors || vendors.some((v) => v.id === p.vendorId)),
    [vendors],
  );
  const selected = places.find((p) => p.id === selectedId);
  const vendor = selected?.vendorId ? vendors?.find((v) => v.id === selected.vendorId) : undefined;
  const onMap = new Set(CAMPUS_PLACES.map((p) => p.vendorId).filter(Boolean));
  const elsewhere = (vendors ?? []).filter((v) => !onMap.has(v.id));
  const canteens = places.filter((p) => p.category === "canteen");

  const select = useCallback((p: CampusPlace) => setSelectedId((id) => (id === p.id ? undefined : p.id)), []);
  const close = useCallback(() => setSelectedId(undefined), []);

  return (
    <div className="space-y-6">
      <PageIntro
        crumb="Customer / Campus map"
        title="Explore the campus."
        subtitle="Tap a canteen to see it and open its store, or a building to see what it looks like. Drag to move, scroll or pinch to zoom."
      />
      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">Canteen details could not be loaded: {error}</p>}

      <div className="relative h-[64vh] min-h-[400px] overflow-hidden rounded-3xl border border-border shadow-[var(--shadow-raised)] sm:h-[min(78vh,760px)]">
        <CampusWorldMap places={places} selectedId={selectedId} onSelect={select}>
          {selected && <PlacePanel place={selected} vendor={vendor} onClose={close} />}
        </CampusWorldMap>
      </div>

      <section aria-label="Canteens on the map">
        <h2 className="mb-3 flex items-center gap-2 font-display text-base font-bold">
          <span className="h-2.5 w-2.5 rounded-full" style={{ background: CATEGORY_COLOR.canteen }} />
          Canteens on the map
        </h2>
        <ul className="flex flex-wrap gap-2">
          {canteens.map((p) => {
            const v = vendors?.find((x) => x.id === p.vendorId);
            return (
              <li key={p.id}>
                <button
                  type="button"
                  onClick={() => select(p)}
                  aria-pressed={selectedId === p.id}
                  className="inline-flex items-center gap-2 rounded-full border border-border bg-surface px-3.5 py-2 text-sm font-medium transition-colors hover:border-[#F59E0B] aria-pressed:border-[#F59E0B] aria-pressed:bg-[#F59E0B]/10"
                >
                  {p.name}
                  {v && <span className={v.openNow ? "text-xs text-brand" : "text-xs text-muted"}>{v.openNow ? "Open" : "Closed"}</span>}
                </button>
              </li>
            );
          })}
        </ul>
        {elsewhere.length > 0 && (
          <div className="mt-5">
            <p className="mb-2 text-sm text-muted">More cafeterias on J-Eats (not on the campus map yet)</p>
            <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {elsewhere.map((v) => (
                <li key={v.id}>
                  <Link href={storeHref(v.id)} className="flex items-center gap-3 rounded-2xl border border-border bg-surface px-4 py-3 text-sm hover:bg-surface-2">
                    <Store className="h-4 w-4 text-muted" />
                    <span className="min-w-0 flex-1 truncate font-medium">{v.name}</span>
                    <ChevronRight className="h-4 w-4 text-muted" />
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>
    </div>
  );
}
