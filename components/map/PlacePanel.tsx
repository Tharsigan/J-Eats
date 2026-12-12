"use client";

import { CATEGORY_COLOR, storeHref, type CampusPlace } from "@/lib/campus-map/places";
import type { Vendor } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Clock, ImageOff, MapPin, Sparkles, Store, Users, X } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useEffect, useState } from "react";

type VendorInfo = Vendor & { queue?: number };

/**
 * The panel a canteen or building sticker opens: a 16:9 photo, the official name and, for a
 * canteen, the details J-Eats already has plus "Open This Store". A card in the map's corner on
 * desktop, a sheet along the bottom of the map on phones. Closing it leaves the map where it was.
 */
export function PlacePanel({
  place,
  vendor,
  onClose,
  action,
}: {
  place: CampusPlace;
  vendor?: VendorInfo;
  onClose: () => void;
  /** Replaces "Open This Store" for a canteen (the rider map shows that canteen's jobs instead). */
  action?: React.ReactNode;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const isCanteen = place.category === "canteen";
  const color = CATEGORY_COLOR[place.category];

  return (
    <div
      role="dialog"
      aria-label={place.name}
      onPointerDown={(e) => e.stopPropagation()}
      onDoubleClick={(e) => e.stopPropagation()}
      className={cn(
        "absolute z-40 cursor-auto overflow-hidden rounded-3xl border border-border bg-surface text-text shadow-[0_24px_60px_-20px_rgba(15,29,58,0.45),0_4px_14px_-6px_rgba(15,29,58,0.18)]",
        "inset-x-2 bottom-2 max-h-[calc(100%-16px)] overflow-y-auto sm:inset-x-auto sm:bottom-auto sm:right-4 sm:top-4 sm:w-[340px]",
        "rise-in",
      )}
    >
      <div className="relative aspect-video w-full overflow-hidden bg-surface-2">
        <Photo key={place.id} src={place.photo} alt={place.name} />
        <div className="absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-black/35 to-transparent" />
        <span
          className="absolute bottom-3 left-3 inline-flex items-center gap-1.5 rounded-full bg-white/95 px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide text-[#0f1d3a] shadow-sm"
        >
          <span className="h-2 w-2 rounded-full" style={{ background: color }} />
          {isCanteen ? "Canteen" : "University building"}
        </span>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="absolute right-3 top-3 grid h-9 w-9 place-items-center rounded-full bg-white/95 text-[#0f1d3a] shadow-md transition hover:scale-105 hover:bg-white"
        >
          <X className="h-4 w-4" strokeWidth={2.4} />
        </button>
      </div>

      <div className="p-4 sm:p-5">
        <h2 className="font-display text-xl font-bold leading-tight tracking-[-0.02em]">{place.name}</h2>

        {isCanteen && (
          <>
            {vendor ? (
              <>
                {vendor.name.toLowerCase() !== place.name.toLowerCase() && <p className="mt-0.5 text-xs text-muted">On J-Eats as {vendor.name}</p>}
                <ul className="mt-3 space-y-1.5 text-sm">
                  <li className="flex items-center gap-2">
                    <Clock className="h-4 w-4 shrink-0 text-muted" />
                    <span className={cn("font-semibold", vendor.openNow ? "text-brand" : "text-muted")}>{vendor.openNow ? "Open now" : "Closed"}</span>
                    <span className="text-muted">
                      · {vendor.opensAt ? `${vendor.opensAt} – ` : "closes "}
                      {vendor.closesAt}
                    </span>
                  </li>
                  {typeof vendor.queue === "number" && (
                    <li className="flex items-center gap-2 text-muted">
                      <Users className="h-4 w-4 shrink-0" />
                      {vendor.queue === 0 ? "No queue right now" : `${vendor.queue} in the queue`}
                    </li>
                  )}
                  {vendor.location && (
                    <li className="flex items-center gap-2 text-muted">
                      <MapPin className="h-4 w-4 shrink-0" />
                      <span className="truncate">{vendor.location}</span>
                    </li>
                  )}
                  {vendor.cleanlinessRating ? (
                    <li className="flex items-center gap-2 text-muted">
                      <Sparkles className="h-4 w-4 shrink-0" />
                      Cleanliness {vendor.cleanlinessRating.toFixed(1)} / 5
                    </li>
                  ) : null}
                </ul>
                {action ?? (
                  <Link
                    href={storeHref(vendor.id)}
                    className="mt-4 inline-flex h-12 w-full items-center justify-center gap-2 rounded-full bg-[#F59E0B] text-[15px] font-bold text-[#1f1300] shadow-[0_1px_0_rgba(255,255,255,0.35)_inset,0_6px_16px_-6px_rgba(245,158,11,0.7)] transition hover:bg-[#ea960a] active:translate-y-px focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--focus)]"
                  >
                    <Store className="h-4 w-4" />
                    Open This Store
                  </Link>
                )}
              </>
            ) : (
              <p className="mt-2 text-sm text-muted">Loading this canteen&apos;s details…</p>
            )}
          </>
        )}
      </div>
    </div>
  );
}

/** Fixed 16:9 frame; fades in when loaded, shows a quiet placeholder if the photo is missing. */
function Photo({ src, alt }: { src?: string; alt: string }) {
  const [state, setState] = useState<"loading" | "ok" | "error">(src ? "loading" : "error");
  return (
    <>
      {state !== "ok" && (
        <div className={cn("absolute inset-0 grid place-items-center text-muted", state === "loading" && "animate-pulse")}>
          {state === "error" && (
            <span className="flex flex-col items-center gap-1 text-xs">
              <ImageOff className="h-5 w-5" />
              Photo not available
            </span>
          )}
        </div>
      )}
      {src && state !== "error" && (
        <Image
          src={src}
          alt={alt}
          fill
          unoptimized
          sizes="(max-width: 640px) 100vw, 340px"
          onLoad={() => setState("ok")}
          onError={() => setState("error")}
          className={cn("object-cover transition-opacity duration-300", state === "ok" ? "opacity-100" : "opacity-0")}
        />
      )}
    </>
  );
}
