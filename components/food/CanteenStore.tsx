"use client";

import { CanteenStrip } from "./CanteenStrip";
import { FoodCard } from "./FoodCard";
import { GRID, GridSizeToggle, useGridCols } from "./GridSize";
import { useQuickAdd } from "./useQuickAdd";
import { FeaturedFoods } from "@/components/promotions/Carousels";
import { Button } from "@/components/ui/Button";
import { listMenu, listVendors } from "@/lib/api/menu";
import { canteenPhoto } from "@/lib/campus-map/places";
import { useApi } from "@/lib/hooks/useApi";
import { useStickyHeaderOffset } from "@/lib/hooks/useStickyHeaderOffset";
import type { MenuItem } from "@/lib/types";
import { cn } from "@/lib/utils";
import { ArrowLeft, Clock, MapPin, Search, Sparkles, Star, Users } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useMemo, useState } from "react";

/** How a canteen's menu is grouped, in this order; any other category follows alphabetically. */
const CATEGORY_ORDER = ["Rice & Curry", "Kottu", "South Indian", "Breakfast", "Buns", "Quick bite", "Snacks", "Desserts", "Drinks"];
const ALL = "All";

function byCategory(items: MenuItem[]) {
  const groups = new Map<string, MenuItem[]>();
  for (const m of items) groups.set(m.category, [...(groups.get(m.category) ?? []), m]);
  const rank = (c: string) => (CATEGORY_ORDER.includes(c) ? CATEGORY_ORDER.indexOf(c) : CATEGORY_ORDER.length);
  return [...groups.entries()].sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b));
}

const soldOut = (m: MenuItem) => m.stock === 0 || !m.available;

/**
 * One canteen's own page: its real photo at the top, then its menu grouped under
 * category buttons. Food comes from GET /menu?vendor=, the canteen from GET /vendors.
 */
export function CanteenStore({
  vendorId,
  itemHrefBase,
  exploreHref,
}: {
  vendorId: string;
  itemHrefBase: string;
  /** Explore Food (the list of every canteen), for the back link and the other canteens. */
  exploreHref: string;
}) {
  const vendorsApi = useApi(listVendors);
  const vendors = vendorsApi.data;
  const canteen = vendors?.find((v) => v.id === vendorId);
  const menuApi = useApi(() => listMenu(vendorId), [vendorId]);
  const menu = useMemo(() => (menuApi.data ?? []).filter((m) => m.vendorId === vendorId), [menuApi.data, vendorId]);
  const quickAdd = useQuickAdd();
  const [cols, setCols] = useGridCols();
  const [cat, setCat] = useState(ALL);
  const [q, setQ] = useState("");
  useStickyHeaderOffset();

  const groups = useMemo(() => byCategory(menu), [menu]);
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return groups
      .filter(([c]) => cat === ALL || c === cat)
      .map(([c, items]) => [c, items.filter((m) => !needle || `${m.name} ${m.tags.join(" ")}`.toLowerCase().includes(needle))] as const)
      .map(([c, items]) => [c, [...items].sort((a, b) => Number(soldOut(a)) - Number(soldOut(b)))] as const)
      .filter(([, items]) => items.length > 0);
  }, [groups, cat, q]);
  const shownCount = shown.reduce((n, [, items]) => n + items.length, 0);
  const photo = canteenPhoto(vendorId) ?? menu.find((m) => m.image.startsWith("/"))?.image;
  const topPick = [...menu].filter((m) => !soldOut(m)).sort((a, b) => b.rating - a.rating)[0];
  const loading = menuApi.loading || vendorsApi.loading;
  const unknown = !vendorsApi.loading && !vendorsApi.error && vendors && !canteen;

  if (unknown) {
    return (
      <div className="space-y-8">
        <div className="rounded-2xl border border-dashed border-border-strong px-6 py-14 text-center">
          <p className="font-display text-lg font-bold">This canteen isn&apos;t on J-Eats right now.</p>
          <p className="mt-1 text-sm text-muted">It may have closed its online store. Pick another canteen below.</p>
          <Link href={exploreHref} className="mt-4 inline-block text-sm font-semibold text-brand hover:underline">
            Back to Explore Food
          </Link>
        </div>
        <CanteenStrip vendors={vendors} hrefBase={exploreHref} title="Other canteens" />
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <Link href={exploreHref} className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-text">
        <ArrowLeft aria-hidden className="h-4 w-4" /> All canteens
      </Link>

      {/* Hero: the canteen's real photo */}
      <section className="relative overflow-hidden rounded-3xl bg-navy text-white shadow-[var(--shadow-raised)]">
        <div className="relative h-56 sm:h-64 lg:h-72">
          {photo ? (
            <Image src={photo} alt={canteen ? `${canteen.name}` : ""} fill priority sizes="(min-width: 1280px) 1200px, 100vw" className="object-cover" />
          ) : (
            <div className="skeleton absolute inset-0 rounded-none" />
          )}
          <div aria-hidden className="absolute inset-0 bg-gradient-to-t from-[rgba(9,22,50,0.95)] via-[rgba(9,22,50,0.45)] to-[rgba(9,22,50,0.1)]" />
          <div className="absolute inset-x-0 bottom-0 p-4 sm:p-6">
            {canteen ? (
              <>
                <span
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold",
                    canteen.openNow ? "bg-[#45c46c] text-[#05210f]" : "bg-white/20 text-white",
                  )}
                >
                  <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />
                  {canteen.openNow ? "Open now" : "Closed now"}
                </span>
                <h1 className="mt-2 text-[1.75rem] font-bold leading-tight text-white sm:text-[2.5rem]">{canteen.name}</h1>
                <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px] text-white/85 sm:text-sm">
                  <span className="inline-flex items-center gap-1.5">
                    <MapPin aria-hidden className="h-3.5 w-3.5" /> {canteen.location}
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <Clock aria-hidden className="h-3.5 w-3.5" /> {canteen.opensAt ? `${canteen.opensAt} – ` : "Until "}
                    {canteen.closesAt}
                  </span>
                  {canteen.openNow && (
                    <span className="inline-flex items-center gap-1.5">
                      <Users aria-hidden className="h-3.5 w-3.5" /> {canteen.queue} in the queue
                    </span>
                  )}
                  {canteen.cleanlinessRating ? (
                    <span className="inline-flex items-center gap-1.5">
                      <Star aria-hidden className="h-3.5 w-3.5 fill-star text-star" /> {canteen.cleanlinessRating.toFixed(1)} cleanliness
                    </span>
                  ) : null}
                  {menu.length > 0 && <span>{menu.length} items</span>}
                </p>
              </>
            ) : (
              <div className="h-20 w-64 max-w-full animate-pulse rounded-xl bg-white/15" />
            )}
          </div>
        </div>
      </section>

      {canteen && !canteen.openNow && (
        <p className="rounded-xl border border-border bg-surface-2 px-4 py-2.5 text-sm text-muted">
          {canteen.name} is closed right now{canteen.opensAt ? ` and opens at ${canteen.opensAt}` : ""}. You can still browse the menu.
        </p>
      )}

      <FeaturedFoods vendorId={vendorId} canteen={canteen} itemHref={(m) => `${itemHrefBase}/${m.id}`} onAdd={quickAdd} />

      {/* Category buttons and search stay in view while the menu scrolls */}
      <div className="sticky top-[var(--explore-top,6.5rem)] z-20 -mx-4 border-y border-border bg-bg/90 px-4 py-2.5 backdrop-blur sm:mx-0 sm:rounded-2xl sm:border sm:px-3">
        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Menu category" className="-mx-1 flex min-w-0 flex-1 gap-2 overflow-x-auto px-1 pb-0.5">
            {[ALL, ...groups.map(([c]) => c)].map((c) => {
              const on = cat === c;
              const n = c === ALL ? menu.length : (groups.find(([g]) => g === c)?.[1].length ?? 0);
              return (
                <button
                  key={c}
                  type="button"
                  aria-pressed={on}
                  onClick={() => setCat(c)}
                  className={cn(
                    "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border px-3.5 text-[13px] font-medium transition-colors",
                    on ? "border-navy bg-navy text-on-navy dark:border-blue dark:bg-blue-soft dark:text-blue" : "border-border bg-surface text-muted hover:border-border-strong hover:text-text",
                  )}
                >
                  {c}
                  <span className={cn("num text-[11px]", on ? "opacity-80" : "text-subtle")}>{n}</span>
                </button>
              );
            })}
          </div>
          <label className="flex h-8 w-full items-center gap-2 rounded-full border border-border-strong bg-surface px-3 focus-within:border-brand sm:w-56">
            <Search aria-hidden className="h-3.5 w-3.5 shrink-0 text-muted" />
            <span className="sr-only">Search this menu</span>
            <input
              type="search"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={`Search ${canteen?.name ?? "this canteen"}`}
              className="h-full w-full min-w-0 bg-transparent text-[13px] outline-none placeholder:text-subtle"
            />
          </label>
          <GridSizeToggle cols={cols} onChange={setCols} />
        </div>
      </div>

      {topPick && cat === ALL && !q && (
        <Link
          href={`${itemHrefBase}/${topPick.id}`}
          className="flex items-center gap-3 rounded-2xl border border-border bg-[linear-gradient(90deg,color-mix(in_srgb,var(--brand)_12%,transparent),transparent)] px-4 py-3 text-sm hover:border-border-strong"
        >
          <Sparkles aria-hidden className="h-4 w-4 shrink-0 text-brand" />
          <span className="min-w-0 flex-1">
            <span className="font-semibold">Top pick here:</span> {topPick.name}
          </span>
          <span className="font-semibold text-brand">View</span>
        </Link>
      )}

      {menuApi.error && !menuApi.data ? (
        <div role="alert" className="rounded-2xl border border-dashed border-border-strong px-6 py-12 text-center">
          <p className="font-display font-bold">Couldn&apos;t load the menu.</p>
          <p className="mt-1 text-sm text-muted">{menuApi.error}</p>
          <Button variant="outline" size="sm" className="mt-4" onClick={() => void menuApi.reload()}>
            Try again
          </Button>
        </div>
      ) : loading && menu.length === 0 ? (
        <div className={cn("grid gap-3", GRID[cols])}>
          {Array.from({ length: cols * 2 }).map((_, i) => (
            <div key={i} className="skeleton h-64 rounded-2xl" />
          ))}
        </div>
      ) : shownCount === 0 ? (
        <div className="rounded-2xl border border-dashed border-border-strong px-6 py-12 text-center">
          <p className="font-display font-bold">{menu.length === 0 ? "No meals are listed here yet." : `No meals match “${q.trim()}”.`}</p>
          {menu.length > 0 && (
            <Button variant="outline" size="sm" className="mt-4" onClick={() => (setQ(""), setCat(ALL))}>
              Show the whole menu
            </Button>
          )}
        </div>
      ) : (
        <div className="space-y-7">
          {shown.map(([c, items]) => (
            <section key={c} aria-labelledby={`cat-${c}`}>
              <h2 id={`cat-${c}`} className="mb-3 flex items-baseline gap-2 text-base font-bold sm:text-lg">
                {c}
                <span className="num text-xs font-medium text-muted">{items.length}</span>
              </h2>
              <div className={cn("grid gap-3", GRID[cols])}>
                {items.map((m) => (
                  <FoodCard
                    key={m.id}
                    item={m}
                    href={`${itemHrefBase}/${m.id}`}
                    vendorName={canteen?.name}
                    onAdd={() => quickAdd(m)}
                    compact={cols >= 4}
                  />
                ))}
              </div>
            </section>
          ))}
        </div>
      )}

      <div className="border-t border-border pt-6">
        <CanteenStrip vendors={vendors} hrefBase={exploreHref} currentId={vendorId} title="Other canteens" />
      </div>
    </div>
  );
}
