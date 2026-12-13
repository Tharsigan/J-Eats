"use client";

import { canteenPhoto } from "@/lib/campus-map/places";
import type { Vendor } from "@/lib/types";
import { cn } from "@/lib/utils";
import { ChevronLeft, ChevronRight, Clock, Users, Utensils } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useRef } from "react";

/** One accent per canteen tile, so the strip reads as colourful rather than a row of grey photos. */
const ACCENTS = ["#f59e0b", "#22c55e", "#3b82f6", "#ec4899", "#14b8a6", "#8b5cf6", "#ef4444", "#0ea5e9", "#84cc16", "#f97316"];

/**
 * "Find your canteen": a horizontally scrolling row of photo tiles, one per canteen,
 * each opening that canteen's own page (`${hrefBase}/${vendor id}`).
 */
export function CanteenStrip({
  vendors,
  hrefBase,
  currentId,
  title = "Find your canteen",
}: {
  vendors: (Vendor & { queue?: number })[] | undefined;
  hrefBase: string;
  currentId?: string;
  title?: string;
}) {
  const scroller = useRef<HTMLUListElement>(null);
  const nudge = (dir: 1 | -1) => scroller.current?.scrollBy({ left: dir * scroller.current.clientWidth * 0.8, behavior: "smooth" });
  const list = (vendors ?? []).filter((v) => v.id !== currentId);

  return (
    <section aria-labelledby="find-canteen">
      <div className="mb-3 flex items-end justify-between gap-3">
        <div>
          <h2 id="find-canteen" className="border-l-[3px] border-brand pl-3 text-xl font-extrabold leading-tight sm:text-[1.375rem]">
            {title}
          </h2>
          {vendors && <p className="mt-1 pl-[15px] text-xs text-muted sm:text-sm">Tap a canteen to open its menu.</p>}
        </div>
        <div className="hidden gap-1.5 sm:flex">
          <button type="button" aria-label="Scroll canteens left" onClick={() => nudge(-1)} className="grid h-8 w-8 place-items-center rounded-full border border-border bg-surface text-muted hover:text-text">
            <ChevronLeft aria-hidden className="h-4 w-4" />
          </button>
          <button type="button" aria-label="Scroll canteens right" onClick={() => nudge(1)} className="grid h-8 w-8 place-items-center rounded-full border border-border bg-surface text-muted hover:text-text">
            <ChevronRight aria-hidden className="h-4 w-4" />
          </button>
        </div>
      </div>
      <ul
        ref={scroller}
        className="-mx-4 flex snap-x snap-mandatory gap-3 overflow-x-auto px-4 pb-2 [scrollbar-width:thin] sm:mx-0 sm:px-0"
      >
        {list.map((v, i) => {
          const photo = canteenPhoto(v.id);
          const accent = ACCENTS[i % ACCENTS.length];
          return (
            <li key={v.id} className="w-[13.5rem] shrink-0 snap-start sm:w-[15rem]">
              <Link
                href={`${hrefBase}/${encodeURIComponent(v.id)}`}
                className="media-zoom group relative block aspect-[4/3] overflow-hidden rounded-2xl bg-navy shadow-[var(--shadow)] ring-offset-2 transition-shadow hover:shadow-[var(--shadow-raised)] focus-visible:ring-2"
                style={{ ["--accent" as string]: accent }}
              >
                {photo ? (
                  <Image src={photo} alt="" fill sizes="240px" className={cn("object-cover", !v.openNow && "grayscale-[50%]")} />
                ) : (
                  <span aria-hidden className="absolute inset-0 bg-[linear-gradient(135deg,var(--accent),#0f1d3a)]" />
                )}
                <span aria-hidden className="absolute inset-0 bg-gradient-to-t from-[rgba(9,22,50,0.92)] via-[rgba(9,22,50,0.25)] to-transparent" />
                <span aria-hidden className="absolute inset-x-0 top-0 h-1.5 bg-[var(--accent)]" />
                <span
                  className={cn(
                    "absolute left-2.5 top-3.5 inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-semibold shadow-sm",
                    v.openNow ? "bg-white/95 text-[#0f7a3a]" : "bg-black/60 text-white",
                  )}
                >
                  <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />
                  {v.openNow ? "Open" : "Closed"}
                </span>
                <span className="absolute inset-x-0 bottom-0 p-3 text-white">
                  <span className="flex items-center gap-2">
                    <span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-[var(--accent)] text-white">
                      <Utensils aria-hidden className="h-3.5 w-3.5" />
                    </span>
                    <span className="min-w-0 flex-1 truncate font-display text-[15px] font-bold">{v.name}</span>
                    <ChevronRight aria-hidden className="h-4 w-4 shrink-0 transition-transform group-hover:translate-x-0.5" />
                  </span>
                  <span className="mt-1.5 flex items-center gap-3 text-[11px] text-white/80">
                    <span className="inline-flex items-center gap-1">
                      <Clock aria-hidden className="h-3 w-3" />
                      {v.openNow ? `Until ${v.closesAt}` : v.opensAt ? `Opens ${v.opensAt}` : "Closed"}
                    </span>
                    {v.openNow && typeof v.queue === "number" && (
                      <span className="inline-flex items-center gap-1">
                        <Users aria-hidden className="h-3 w-3" />
                        {v.queue} waiting
                      </span>
                    )}
                  </span>
                </span>
              </Link>
            </li>
          );
        })}
        {!vendors && Array.from({ length: 5 }).map((_, i) => <li key={i} className="skeleton aspect-[4/3] w-[13.5rem] shrink-0 rounded-2xl sm:w-[15rem]" />)}
      </ul>
    </section>
  );
}
