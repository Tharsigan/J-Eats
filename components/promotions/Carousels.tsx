"use client";

import { SafeImage } from "@/components/ui/SafeImage";
import { listLiveAds, listVendorFeatured, type FeaturedFood, type LiveAd } from "@/lib/api/promotions";
import { useApi } from "@/lib/hooks/useApi";
import type { MenuItem, Vendor } from "@/lib/types";
import { cn, formatRs } from "@/lib/utils";
import { ChevronLeft, ChevronRight, Clock, Plus, Sparkles } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

const ROTATE_MS = 6000;

/** Index stepping shared by both carousels: wraps around, pauses on hover/focus, respects reduced motion. */
function useRotation(count: number, auto: boolean) {
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(false);
  const i = count ? index % count : 0;
  useEffect(() => {
    if (!auto || paused || count < 2) return;
    if (typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const t = window.setInterval(() => setIndex((n) => (n + 1) % count), ROTATE_MS);
    return () => window.clearInterval(t);
  }, [auto, paused, count]);
  return {
    i,
    go: (n: number) => setIndex(((n % count) + count) % count),
    pauseProps: {
      onMouseEnter: () => setPaused(true),
      onMouseLeave: () => setPaused(false),
      onFocus: () => setPaused(true),
      onBlur: () => setPaused(false),
    },
  };
}

function Arrows({ onPrev, onNext, label }: { onPrev: () => void; onNext: () => void; label: string }) {
  const cls = "grid h-8 w-8 place-items-center rounded-full bg-black/45 text-white backdrop-blur transition hover:bg-black/65 focus-visible:outline focus-visible:outline-2 focus-visible:outline-white";
  return (
    <>
      <button type="button" aria-label={`Previous ${label}`} onClick={onPrev} className={cn(cls, "absolute left-2 top-1/2 -translate-y-1/2")}>
        <ChevronLeft className="h-4 w-4" />
      </button>
      <button type="button" aria-label={`Next ${label}`} onClick={onNext} className={cn(cls, "absolute right-2 top-1/2 -translate-y-1/2")}>
        <ChevronRight className="h-4 w-4" />
      </button>
    </>
  );
}

function Dots({ count, index, onPick, label, className }: { count: number; index: number; onPick: (n: number) => void; label: string; className?: string }) {
  if (count < 2) return null;
  return (
    <div className={cn("flex justify-center gap-1.5", className)} role="group" aria-label={`Choose ${label}`}>
      {Array.from({ length: count }, (_, n) => (
        <button key={n} type="button" aria-label={`${label} ${n + 1} of ${count}`} aria-current={n === index ? "true" : undefined} onClick={() => onPick(n)}
          className={cn("h-1.5 rounded-full transition-all", n === index ? "w-5 bg-current" : "w-1.5 bg-current opacity-40")} />
      ))}
    </div>
  );
}

// ======================================================================= System A
/**
 * Explore Foods ads: approved 24-hour banners. Refreshes itself when the next ad starts or ends,
 * so an expired ad disappears without a reload. Renders nothing when no ad is live.
 */
export function ExploreAdsCarousel({ canteenHref }: { canteenHref: (vendorId: string) => string }) {
  const { data, reload } = useApi(listLiveAds, [], 60_000);
  const ads = data?.ads ?? [];
  const { i, go, pauseProps } = useRotation(ads.length, true);

  // Refetch right after the next start/end, whatever the polling interval.
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => {
    window.clearTimeout(timer.current);
    if (!data?.nextChangeAt) return;
    const wait = new Date(data.nextChangeAt).getTime() - new Date(data.serverTime).getTime() + 1000;
    if (wait > 0 && wait < 2 ** 31 - 1) timer.current = window.setTimeout(() => void reload(), wait);
    return () => window.clearTimeout(timer.current);
  }, [data?.nextChangeAt, data?.serverTime, reload]);

  if (!ads.length) return null;
  const ad: LiveAd = ads[i];
  return (
    <section aria-roledescription="carousel" aria-label="Cafeteria ads" className="relative" {...pauseProps}>
      <div className="relative overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow)]">
        <Link key={ad.id} href={canteenHref(ad.vendorId)} aria-roledescription="slide"
          aria-label={`${ad.title}, ${ad.vendorName ?? "cafeteria"}. Ad ${i + 1} of ${ads.length}`}
          className="group grid sm:grid-cols-[minmax(0,22rem)_1fr] sm:items-center">
          <div className="relative overflow-hidden bg-surface-2" style={{ aspectRatio: "16 / 9" }}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={ad.imageUrl} alt="" className="h-full w-full object-cover transition duration-500 group-hover:scale-[1.03]" />
          </div>
          <div className="min-w-0 px-4 pb-8 pt-3 sm:px-6 sm:py-5">
            <p className="text-[11px] font-bold uppercase tracking-[0.12em] text-muted">Sponsored · {ad.vendorName}</p>
            <p className="mt-1 font-display text-lg font-bold leading-snug sm:text-xl">{ad.title}</p>
            <p className="mt-1 line-clamp-2 text-sm text-muted">{ad.description}</p>
            <span className="mt-2 inline-block text-sm font-semibold text-brand group-hover:underline">See the menu</span>
          </div>
        </Link>
        {ads.length > 1 && (
          <div className="absolute bottom-2 right-3 flex items-center gap-2 sm:bottom-3">
            <Dots count={ads.length} index={i} onPick={go} label="Ad" className="text-text" />
            <button type="button" aria-label="Previous ad" onClick={() => go(i - 1)} className="grid h-7 w-7 place-items-center rounded-full border border-border bg-surface hover:bg-surface-2"><ChevronLeft className="h-4 w-4" /></button>
            <button type="button" aria-label="Next ad" onClick={() => go(i + 1)} className="grid h-7 w-7 place-items-center rounded-full border border-border bg-surface hover:bg-surface-2"><ChevronRight className="h-4 w-4" /></button>
          </div>
        )}
      </div>
    </section>
  );
}

// ======================================================================= System B
/**
 * A cafeteria's featured foods (at most 3) above its menu: 4:3 photo, name, current price,
 * availability and Add through the normal cart. Renders nothing when there are none.
 */
export function FeaturedFoods({
  vendorId,
  canteen,
  itemHref,
  onAdd,
}: {
  vendorId: string;
  canteen?: Vendor;
  itemHref: (m: MenuItem) => string;
  onAdd: (m: MenuItem) => void;
}) {
  const { data } = useApi(() => listVendorFeatured(vendorId), [vendorId]);
  const items = data ?? [];
  const { i, go, pauseProps } = useRotation(items.length, false);
  if (!items.length) return null;

  return (
    <section aria-labelledby="featured-heading" className="rounded-3xl border border-brand/30 bg-brand-soft/40 p-4 sm:p-5" {...pauseProps}>
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 id="featured-heading" className="flex items-center gap-2 font-display text-base font-bold sm:text-lg">
          <Sparkles aria-hidden className="h-4 w-4 text-brand" /> Featured by {canteen?.name ?? "this canteen"}
        </h2>
        {canteen && (
          <span className="inline-flex items-center gap-1 text-xs text-muted">
            <Clock aria-hidden className="h-3.5 w-3.5" /> {canteen.openNow ? "Open now" : "Closed now"} · {canteen.opensAt ? `${canteen.opensAt} – ` : "until "}{canteen.closesAt}
          </span>
        )}
      </div>
      {/* Phones: one at a time with arrows. Wider screens: all of them side by side. */}
      <ul className="grid gap-3 sm:grid-cols-3 lg:max-w-4xl">
        {items.map((f, n) => (
          <li key={f.itemId} className={cn(n !== i && "hidden sm:block")}>
            <FeaturedCard food={f} href={itemHref(f.item)} onAdd={() => onAdd(f.item)} closed={canteen ? !canteen.openNow : false}>
              {items.length > 1 && <span className="sm:hidden"><Arrows label="featured food" onPrev={() => go(i - 1)} onNext={() => go(i + 1)} /></span>}
            </FeaturedCard>
          </li>
        ))}
      </ul>
      <Dots count={items.length} index={i} onPick={go} label="Featured food" className="mt-3 text-brand sm:hidden" />
    </section>
  );
}

function FeaturedCard({ food, href, onAdd, closed, children }: { food: FeaturedFood; href: string; onAdd: () => void; closed: boolean; children?: React.ReactNode }) {
  const m = food.item;
  return (
    <article className="h-full overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow)]">
      <div className="relative" style={{ aspectRatio: "4 / 3" }}>
        <Link href={href} aria-label={m.name} className="absolute inset-0">
          <SafeImage src={food.imageUrl} alt={m.name} fill sizes="(min-width: 640px) 33vw, 100vw" className="object-cover" />
        </Link>
        {children}
      </div>
      <div className="flex items-end justify-between gap-2 p-3">
        <div className="min-w-0">
          <Link href={href} className="block truncate font-semibold hover:underline">{m.name}</Link>
          <p className="num text-sm font-bold text-brand">{formatRs(m.price)}</p>
          <p className="text-xs text-muted">{closed ? "Order ahead · kitchen closed now" : m.stock <= 5 ? `Available · only ${m.stock} left` : "Available"}</p>
        </div>
        <button type="button" onClick={onAdd} aria-label={`Add ${m.name} to cart`}
          className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-brand text-on-brand shadow transition hover:brightness-110">
          <Plus className="h-4 w-4" />
        </button>
      </div>
    </article>
  );
}
