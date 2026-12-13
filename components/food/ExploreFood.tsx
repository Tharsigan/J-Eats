"use client";

import { CanteenStrip } from "./CanteenStrip";
import { FoodCard } from "./FoodCard";
import { GRID, GridSizeToggle, useGridCols } from "./GridSize";
import { useQuickAdd } from "./useQuickAdd";
import { ExploreAdsCarousel } from "@/components/promotions/Carousels";
import { Button, buttonClass } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { listMenu, listVendors } from "@/lib/api/menu";
import { useApi } from "@/lib/hooks/useApi";
import { useStickyHeaderOffset } from "@/lib/hooks/useStickyHeaderOffset";
import type { MenuItem } from "@/lib/types";
import { cn } from "@/lib/utils";
import { AlertTriangle, Bike, ChevronDown, Clock, MapPin, Search, Store, Users, UtensilsCrossed } from "lucide-react";
import { SafeImage } from "@/components/ui/SafeImage";
import Link from "next/link";
import { useMemo, useRef, useState } from "react";

const CATEGORIES = ["All food", "Rice & Curry", "Kottu", "South Indian", "Buns", "Snacks", "Drinks", "Burgers", "Pizza"];
const QUICK = ["Under Rs. 1,500", "4.5+ stars", "Open now", "In stock"] as const;
type Quick = (typeof QUICK)[number];
const SORTS = {
  popular: "Popular",
  "price-asc": "Price: low to high",
  "price-desc": "Price: high to low",
  rating: "Top rated",
  prep: "Fastest prep",
} as const;
type SortKey = keyof typeof SORTS;
/** The picker's "no canteen chosen" value: every canteen's food (the page's original default). */
const ALL = "all";

function matchesCategory(m: MenuItem, cat: string) {
  if (cat === "All food") return true;
  const c = m.category.toLowerCase();
  const name = m.name.toLowerCase();
  if (cat === "Drinks") return c === "cool down" || c === "drinks" || /chocolate|juice|tea|coffee|shake/.test(name);
  if (cat === "Snacks") return ["quick bite", "snacks", "breakfast", "desserts"].includes(c);
  if (cat === "Burgers") return c.includes("burger") || name.includes("burger");
  if (cat === "Pizza") return c.includes("pizza") || name.includes("pizza");
  return m.category === cat;
}

/** Keep the chosen canteen in the address bar (?canteen=) without a reload, so refresh and shared links keep it. */
function rememberCanteen(id: string) {
  const params = new URLSearchParams(window.location.search);
  if (id === ALL) params.delete("canteen");
  else params.set("canteen", id);
  params.delete("q"); // an old "?q=<canteen name>" link would otherwise keep filtering the new canteen
  const qs = params.toString();
  window.history.replaceState(null, "", `${window.location.pathname}${qs ? `?${qs}` : ""}`);
}

export function ExploreFood({
  itemHrefBase = "/food",
  initialQuery = "",
  initialCategory = "All food",
  initialCanteen = "",
  exploreHref = "/explore",
}: {
  itemHrefBase?: string;
  initialQuery?: string;
  initialCategory?: string;
  initialCanteen?: string;
  /** This page's own path; each canteen's page is `${exploreHref}/${vendor id}`. */
  exploreHref?: string;
}) {
  const quickAdd = useQuickAdd();
  const vendorsApi = useApi(listVendors);
  const vendors = vendorsApi.data;
  const [picked, setPicked] = useState(initialCanteen || ALL);
  const [q, setQ] = useState(initialQuery);
  const [cat, setCat] = useState(CATEGORIES.includes(initialCategory) ? initialCategory : "All food");
  const [quick, setQuick] = useState<Quick[]>([]);
  const [sort, setSort] = useState<SortKey>("popular");
  const [cols, chooseCols] = useGridCols();
  const listRef = useRef<HTMLDivElement>(null);

  // The results panel fills the screen below the sticky site header, whichever shell the page is in.
  useStickyHeaderOffset();


  const vendorById = useMemo(() => new Map((vendors ?? []).map((v) => [v.id, v])), [vendors]);
  // A canteen from an old link that is no longer listed (retired or unknown) falls back to every canteen.
  const missingCanteen = picked !== ALL && vendors !== undefined && !vendorById.has(picked);
  const canteenId = missingCanteen ? ALL : picked;
  const canteen = canteenId === ALL ? undefined : vendorById.get(canteenId);

  // The API returns only the chosen canteen's items (GET /menu?vendor=). The result carries the
  // canteen it was fetched for, so the previous canteen's food is never shown while switching.
  const menuApi = useApi(
    () => listMenu(canteenId === ALL ? undefined : canteenId).then((items) => ({ canteenId, items })),
    [canteenId],
  );
  const menuReady = menuApi.data?.canteenId === canteenId;
  const scoped = useMemo(
    () => (menuReady ? menuApi.data!.items.filter((m) => canteenId === ALL || m.vendorId === canteenId) : []),
    [menuReady, menuApi.data, canteenId],
  );
  const loading = !menuReady && !menuApi.error;

  // Only the categories this canteen actually sells (plus the one already chosen).
  const categories = useMemo(
    () => CATEGORIES.filter((c) => c === "All food" || c === cat || scoped.some((m) => matchesCategory(m, c))),
    [scoped, cat],
  );

  const items = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const list = scoped.filter((m) => {
      const v = vendorById.get(m.vendorId);
      const hay = `${m.name} ${m.category} ${m.tags.join(" ")} ${canteenId === ALL ? (v?.name ?? "") : ""}`.toLowerCase();
      if (needle && !hay.includes(needle)) return false;
      if (!matchesCategory(m, cat)) return false;
      if (quick.includes("Under Rs. 1,500") && m.price >= 1500) return false;
      if (quick.includes("4.5+ stars") && m.rating < 4.5) return false;
      if (quick.includes("Open now") && v && !v.openNow) return false;
      if (quick.includes("In stock") && (m.stock === 0 || !m.available)) return false;
      return true;
    });
    const sorted = [...list];
    if (sort === "price-asc") sorted.sort((a, b) => a.price - b.price);
    if (sort === "price-desc") sorted.sort((a, b) => b.price - a.price);
    if (sort === "rating") sorted.sort((a, b) => b.rating - a.rating);
    if (sort === "prep") sorted.sort((a, b) => a.prepMinutes[0] - b.prepMinutes[0]);
    if (sort === "popular") sorted.sort((a, b) => b.reviewCount - a.reviewCount || b.rating - a.rating);
    // Sold-out items sink to the bottom.
    return sorted.sort((a, b) => Number(a.stock === 0 || !a.available) - Number(b.stock === 0 || !b.available));
  }, [scoped, q, cat, quick, sort, vendorById, canteenId]);

  const favourite =
    canteenId === ALL
      ? (scoped.find((m) => m.id === "m_open_chicken_rice") ?? scoped.find((m) => m.favourite))
      : [...scoped].filter((m) => m.available && m.stock > 0).sort((a, b) => b.rating - a.rating)[0];
  const openCount = (vendors ?? []).filter((v) => v.openNow).length;
  // A real dish photo for each category chip, from the menu being browsed.
  const catImage = (c: string) => {
    const pool = c === "All food" ? [...scoped].sort((a, b) => b.reviewCount - a.reviewCount) : scoped.filter((m) => matchesCategory(m, c));
    return (pool.find((m) => m.image.startsWith("/")) ?? pool[0])?.image;
  };
  const filtersOn = q.trim() !== "" || cat !== "All food" || quick.length > 0;

  function choose(id: string) {
    // Search and filters carry over, so "Dosa" at Suziko becomes "Dosa" at Green Cafe.
    setPicked(id);
    rememberCanteen(id);
    listRef.current?.scrollTo({ top: 0 });
  }

  function reset() {
    setCat("All food");
    setQ("");
    setQuick([]);
    setSort("popular");
  }

  const chip = (on: boolean) =>
    cn(
      "h-8 shrink-0 rounded-full border px-3 text-xs font-medium transition-colors",
      on ? "border-brand bg-brand-soft text-brand" : "border-border bg-surface text-muted hover:border-border-strong hover:text-text",
    );

  return (
    <div className="space-y-5">
      {/* Discovery header, in the Home page's type and search style. */}
      <section className="relative isolate overflow-hidden rounded-3xl border border-border bg-surface px-5 py-7 shadow-[var(--shadow)] sm:px-8 sm:py-9">
        <div
          aria-hidden
          className="pointer-events-none absolute -right-24 -top-24 -z-10 h-80 w-80 rounded-full bg-brand-soft opacity-80 blur-2xl"
        />
        <div className="grid items-center gap-6 lg:grid-cols-[minmax(0,1fr)_auto]">
          <div className="max-w-2xl">
            <p className="flex items-center gap-3 text-xs font-bold uppercase tracking-[0.14em] text-brand">
              <span aria-hidden className="h-px w-5 bg-brand" />
              Your next good bite
            </p>
            <h1 className="mt-3 text-[2.125rem] font-extrabold leading-[1.04] tracking-[-0.03em] text-navy sm:text-[2.75rem] dark:text-text">
              Explore <span className="text-brand">food</span> across campus.
            </h1>
            <p className="mt-3 max-w-lg text-[0.9375rem] leading-relaxed text-text/80">
              Explore delicious food from your favourite university canteen.
            </p>
            <label className="mt-5 flex items-center gap-3 rounded-full border border-border bg-bg-elevated p-1.5 pl-5 shadow-[var(--shadow-raised)] transition-[border-color,box-shadow] focus-within:border-brand">
              <Search aria-hidden className="h-5 w-5 shrink-0 text-text/70" />
              <span className="sr-only">Search food</span>
              <input
                type="search"
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder={canteen ? `Search ${canteen.name}'s menu` : "Search for meals or canteens"}
                className="h-11 w-full min-w-0 bg-transparent text-[15px] outline-none placeholder:text-subtle"
              />
              {q && (
                <button type="button" onClick={() => setQ("")} className={buttonClass({ variant: "ghost", size: "sm", className: "shrink-0" })}>
                  Clear
                </button>
              )}
            </label>
          </div>
          <dl className="hidden grid-cols-3 gap-3 sm:grid lg:w-[19rem] lg:grid-cols-1">
            {[
              { icon: UtensilsCrossed, label: canteen ? `Meals at ${canteen.name}` : "Meals listed", value: loading ? "…" : String(scoped.length) },
              { icon: Store, label: "Canteens open now", value: vendors ? `${openCount} of ${vendors.length}` : "…" },
              { icon: Bike, label: "Order for", value: "Pickup or delivery" },
            ].map((st) => (
              <div key={st.label} className="flex flex-col gap-1 rounded-2xl border border-border bg-bg-elevated p-3 lg:flex-row lg:items-center lg:gap-3">
                <span className="hidden h-9 w-9 shrink-0 place-items-center rounded-xl bg-brand-soft text-brand lg:grid">
                  <st.icon aria-hidden className="h-4 w-4" />
                </span>
                <div className="min-w-0">
                  <dt className="truncate text-[11px] font-medium text-muted sm:text-xs">{st.label}</dt>
                  <dd className="num truncate font-display text-sm font-bold sm:text-base">{st.value}</dd>
                </div>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <ExploreAdsCarousel canteenHref={(id) => `${exploreHref}/${encodeURIComponent(id)}`} />

      <CanteenStrip vendors={vendors} hrefBase={exploreHref} />

      <h2 className="sr-only">All food</h2>
      {/* Canteen picker, search and categories in one compact panel */}
      <section
        aria-labelledby="canteen-picker-label"
        className="space-y-4 rounded-2xl border border-border bg-surface p-4 shadow-[var(--shadow)] sm:p-5"
      >
        <div className="grid gap-3">
          <div className="max-w-md">
            <label id="canteen-picker-label" htmlFor="canteen-picker" className="flex items-center gap-2 font-display text-sm font-bold">
              <span className="grid h-6 w-6 place-items-center rounded-full bg-brand-soft text-brand">
                <Store aria-hidden className="h-3.5 w-3.5" />
              </span>
              Select your canteen
            </label>
            {vendorsApi.error && !vendors ? (
              <div role="alert" className="mt-2 flex flex-wrap items-center gap-3 rounded-xl border border-danger/40 bg-danger/5 px-3 py-2 text-sm">
                <span className="inline-flex items-center gap-2 text-danger">
                  <AlertTriangle aria-hidden className="h-4 w-4" /> Couldn&apos;t load the canteens.
                </span>
                <Button size="sm" variant="outline" onClick={() => void vendorsApi.reload()}>
                  Try again
                </Button>
              </div>
            ) : (
              <div className="relative mt-2">
                <select
                  id="canteen-picker"
                  className="field !min-h-11 appearance-none !pr-10 text-[15px] font-semibold"
                  value={vendors ? canteenId : ALL}
                  disabled={!vendors || vendors.length === 0}
                  onChange={(e) => choose(e.target.value)}
                >
                  <option value={ALL}>
                    {!vendors ? "Loading canteens…" : vendors.length === 0 ? "No canteens available" : `All canteens (${vendors.length})`}
                  </option>
                  {(vendors ?? []).map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.name}
                      {v.openNow ? ` · ${v.queue} waiting` : " (closed now)"}
                    </option>
                  ))}
                </select>
                <ChevronDown aria-hidden className="pointer-events-none absolute right-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
              </div>
            )}
          </div>
        </div>

        <div aria-live="polite" className="min-w-0 text-xs sm:text-sm">
          {canteen ? (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <span
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold",
                  canteen.openNow ? "bg-brand-soft text-brand" : "bg-surface-2 text-muted",
                )}
              >
                <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />
                {canteen.openNow ? "Open now" : "Closed now"}
              </span>
              <span className="inline-flex min-w-0 items-center gap-1.5 text-muted">
                <MapPin aria-hidden className="h-3.5 w-3.5 shrink-0" />
                <span className="truncate">{canteen.location}</span>
              </span>
              <span className="inline-flex items-center gap-1.5 text-muted">
                <Clock aria-hidden className="h-3.5 w-3.5" />
                {canteen.opensAt ? `${canteen.opensAt} – ` : "Until "}
                {canteen.closesAt}
              </span>
              {canteen.openNow && (
                <span className="inline-flex items-center gap-1.5 text-muted">
                  <Users aria-hidden className="h-3.5 w-3.5" />
                  {canteen.queue} in the queue
                </span>
              )}
            </div>
          ) : (
            vendors &&
            vendors.length > 0 && (
              <p className="text-muted">
                Showing food from all {vendors.length} canteens. Choose one to see only its menu, prices and availability.
              </p>
            )
          )}
          {missingCanteen && (
            <p className="mt-1 text-xs font-medium text-warn">That canteen isn&apos;t taking orders on J-Eats right now. Showing every canteen.</p>
          )}
        </div>

        <div role="group" aria-label="Food category" className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-0.5 sm:mx-0 sm:flex-wrap sm:px-0">
          {categories.map((c) => {
            const on = cat === c;
            return (
              <button
                key={c}
                type="button"
                aria-pressed={on}
                onClick={() => setCat(c)}
                className={cn(
                  "inline-flex h-10 shrink-0 items-center gap-2 rounded-full border pl-1 pr-4 text-[13px] font-semibold transition-colors",
                  on ? "border-navy bg-navy text-on-navy dark:border-blue dark:bg-blue-soft dark:text-blue" : "border-border bg-surface text-text/80 hover:border-border-strong hover:text-text",
                )}
              >
                <span className="relative h-8 w-8 shrink-0 overflow-hidden rounded-full bg-surface-2">
                  {catImage(c) ? (
                    <SafeImage src={catImage(c)!} alt="" fill sizes="32px" className="object-cover" />
                  ) : (
                    <UtensilsCrossed aria-hidden className="absolute inset-0 m-auto h-4 w-4 text-subtle" />
                  )}
                </span>
                {c}
              </button>
            );
          })}
        </div>
      </section>

      {/* Results. From tablet width up the list scrolls inside this panel, so the toolbar stays in view. */}
      <section
        aria-label="Food"
        className="rounded-2xl border border-border bg-surface shadow-[var(--shadow)] md:flex md:h-[calc(100dvh-var(--explore-top,7rem)-1.5rem)] md:min-h-[26rem] md:flex-col"
      >
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-border px-3 py-2.5 sm:px-4">
          <p className="mr-auto text-sm text-muted" aria-live="polite">
            {loading
              ? "Loading meals…"
              : canteen
                ? `${items.length} of ${scoped.length} meals at ${canteen.name}`
                : `${items.length} meals · ${openCount} of ${vendors?.length ?? 0} canteens open`}
          </p>
          <div role="group" aria-label="Quick filters" className="flex flex-wrap gap-1.5">
            {QUICK.map((t) => {
              const on = quick.includes(t);
              return (
                <button
                  key={t}
                  type="button"
                  aria-pressed={on}
                  onClick={() => setQuick((prev) => (on ? prev.filter((x) => x !== t) : [...prev, t]))}
                  className={chip(on)}
                >
                  {t}
                </button>
              );
            })}
            {filtersOn && (
              <button type="button" className="h-8 px-2 text-xs font-semibold text-brand hover:underline" onClick={reset}>
                Reset
              </button>
            )}
          </div>
          <div className="flex items-center gap-2">
            <GridSizeToggle cols={cols} onChange={chooseCols} />
            <label className="flex items-center gap-1.5 text-sm text-muted">
              <span className="sr-only sm:not-sr-only">Sort</span>
              <select
                className="field !min-h-8 !w-auto !py-1 text-[13px]"
                value={sort}
                onChange={(e) => setSort(e.target.value as SortKey)}
              >
                {Object.entries(SORTS).map(([k, label]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </div>

        <div ref={listRef} className="relative p-3 sm:p-4 md:min-h-0 md:flex-1 md:overflow-y-auto md:overscroll-contain">
          {canteen && !canteen.openNow && (
            <p className="mb-3 rounded-xl border border-border bg-surface-2 px-4 py-2 text-sm text-muted">
              {canteen.name} is closed right now{canteen.opensAt ? ` and opens at ${canteen.opensAt}` : ""}. You can still browse its menu.
            </p>
          )}
          {menuApi.error && !menuReady ? (
            <div role="alert" className="rounded-2xl border border-dashed border-border-strong px-6 py-12 text-center">
              <p className="font-display font-bold">Couldn&apos;t load the menu.</p>
              <p className="mt-1 text-sm text-muted">{menuApi.error}</p>
              <Button variant="outline" size="sm" className="mt-4" onClick={() => void menuApi.reload()}>
                Try again
              </Button>
            </div>
          ) : (
            <div className={cn("grid gap-3", GRID[cols])}>
              {items.map((m) => (
                <FoodCard
                  key={m.id}
                  item={m}
                  href={`${itemHrefBase}/${m.id}`}
                  vendorName={vendorById.get(m.vendorId)?.name}
                  onAdd={() => quickAdd(m)}
                  compact={cols >= 4}
                />
              ))}
              {loading && Array.from({ length: cols * 2 }).map((_, i) => <div key={i} className="skeleton h-64 rounded-2xl" />)}
            </div>
          )}
          {!loading && !menuApi.error && items.length === 0 && (
            <div className="rounded-2xl border border-dashed border-border-strong px-6 py-12 text-center">
              {scoped.length === 0 ? (
                <>
                  <p className="font-display font-bold">{canteen ? `${canteen.name} has no meals listed yet.` : "No meals are listed yet."}</p>
                  {canteen && (
                    <Button variant="outline" size="sm" className="mt-4" onClick={() => choose(ALL)}>
                      Browse all canteens
                    </Button>
                  )}
                </>
              ) : (
                <>
                  <p className="font-display font-bold">
                    No meals match {q.trim() ? `“${q.trim()}”` : "these filters"}
                    {canteen ? ` at ${canteen.name}` : ""}.
                  </p>
                  <p className="mt-1 text-sm text-muted">Try another category, clear the filters{canteen ? " or pick another canteen" : ""}.</p>
                  {filtersOn && (
                    <Button variant="outline" size="sm" className="mt-4" onClick={reset}>
                      Clear filters
                    </Button>
                  )}
                </>
              )}
            </div>
          )}
          {favourite && !loading && (
            <Card tone="muted" className="mt-4 flex flex-wrap items-center justify-between gap-3 p-4">
              <p className="text-sm">
                {canteen
                  ? `Not sure what to order at ${canteen.name}? Try the ${favourite.name}.`
                  : "Not sure what to order? Try the Campus Chicken Rice & Curry. It's a student favourite for a reason."}
              </p>
              <Link href={`${itemHrefBase}/${favourite.id}`} className={buttonClass({ variant: "soft", size: "sm" })}>
                {canteen ? `View ${favourite.name}` : "View campus favourite"}
              </Link>
            </Card>
          )}
        </div>
      </section>
    </div>
  );
}
