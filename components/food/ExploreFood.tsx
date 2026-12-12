"use client";

import { FoodCard } from "./FoodCard";
import { Button, buttonClass } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { listMenu, listVendors } from "@/lib/api/menu";
import { useApi } from "@/lib/hooks/useApi";
import { useCartStore } from "@/lib/stores/cart";
import { useNotifyStore } from "@/lib/stores/notifications";
import type { MenuItem } from "@/lib/types";
import { cn } from "@/lib/utils";
import { AlertTriangle, ChevronDown, Clock, MapPin, Search, Store, Users } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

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
}: {
  itemHrefBase?: string;
  initialQuery?: string;
  initialCategory?: string;
  initialCanteen?: string;
}) {
  const add = useCartStore((s) => s.add);
  const lines = useCartStore((s) => s.lines);
  const toast = useNotifyStore((s) => s.push);
  const vendorsApi = useApi(listVendors);
  const vendors = vendorsApi.data;
  const [picked, setPicked] = useState(initialCanteen || ALL);
  const [q, setQ] = useState(initialQuery);
  const [cat, setCat] = useState(CATEGORIES.includes(initialCategory) ? initialCategory : "All food");
  const [quick, setQuick] = useState<Quick[]>([]);
  const [sort, setSort] = useState<SortKey>("popular");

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
  const filtersOn = q.trim() !== "" || cat !== "All food" || quick.length > 0;

  function choose(id: string) {
    // Search and filters carry over, so "Dosa" at Suziko becomes "Dosa" at Green Cafe.
    setPicked(id);
    rememberCanteen(id);
  }

  function quickAdd(m: MenuItem) {
    const inCart = lines.filter((l) => l.itemId === m.id).reduce((n, l) => n + l.quantity, 0);
    if (inCart + 1 > Math.min(m.stock, m.maxPerOrder)) {
      toast("Limit reached", `You already have the maximum ${m.name} in your cart.`, "error");
      return;
    }
    add({
      itemId: m.id,
      name: m.name,
      image: m.image,
      unitPrice: m.price,
      quantity: 1,
      spice: "medium",
      notes: "",
      fulfillment: "pickup",
      slotId: null,
    });
    toast("Added to cart", `1 × ${m.name}`);
  }

  function reset() {
    setCat("All food");
    setQ("");
    setQuick([]);
    setSort("popular");
  }

  return (
    <div className="space-y-6">
      <div>
        <p className="eyebrow">Your next good bite</p>
        <h1 className="mt-2 text-[1.875rem] font-bold sm:text-[2.25rem]">Explore Food</h1>
        <p className="mt-1.5 text-muted">Explore delicious food from your favourite university canteen.</p>
      </div>

      {/* Canteen picker */}
      <section
        aria-labelledby="canteen-picker-label"
        className="rounded-2xl border border-border bg-surface p-4 shadow-[var(--shadow)] sm:p-5"
      >
        <div className="grid gap-4 md:grid-cols-[minmax(0,22rem)_minmax(0,1fr)] md:items-end">
          <div>
            <label id="canteen-picker-label" htmlFor="canteen-picker" className="flex items-center gap-2 font-display text-sm font-bold">
              <span className="grid h-7 w-7 place-items-center rounded-full bg-brand-soft text-brand">
                <Store aria-hidden className="h-4 w-4" />
              </span>
              Select your canteen
            </label>
            {vendorsApi.error && !vendors ? (
              <div role="alert" className="mt-2.5 flex flex-wrap items-center gap-3 rounded-xl border border-danger/40 bg-danger/5 px-3 py-2.5 text-sm">
                <span className="inline-flex items-center gap-2 text-danger">
                  <AlertTriangle aria-hidden className="h-4 w-4" /> Couldn&apos;t load the canteens.
                </span>
                <Button size="sm" variant="outline" onClick={() => void vendorsApi.reload()}>
                  Try again
                </Button>
              </div>
            ) : (
              <div className="relative mt-2.5">
                <select
                  id="canteen-picker"
                  className="field !min-h-12 appearance-none !pr-10 text-[15px] font-semibold"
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
                      {v.openNow ? "" : " (closed now)"}
                    </option>
                  ))}
                </select>
                <ChevronDown aria-hidden className="pointer-events-none absolute right-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted" />
              </div>
            )}
          </div>

          <div aria-live="polite" className="min-w-0 text-sm">
            {canteen ? (
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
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
              <p className="text-muted">
                {vendors && vendors.length > 0
                  ? `Choose a canteen to see only its menu, prices and availability. Showing food from all ${vendors.length} canteens.`
                  : vendorsApi.loading
                    ? "Loading the canteens…"
                    : ""}
              </p>
            )}
            {missingCanteen && (
              <p className="mt-1.5 text-xs font-medium text-warn">That canteen isn&apos;t taking orders on J-Eats right now. Showing every canteen.</p>
            )}
          </div>
        </div>
      </section>

      <label className="flex items-center gap-3 rounded-xl border border-border-strong bg-surface px-4 shadow-[var(--shadow)] transition-[border-color,box-shadow] focus-within:border-brand focus-within:shadow-[0_0_0_3px_color-mix(in_srgb,var(--brand)_20%,transparent)]">
        <Search aria-hidden className="h-4 w-4 shrink-0 text-muted" />
        <span className="sr-only">Search food</span>
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={canteen ? `Search ${canteen.name}'s menu` : "Search for meals or canteens"}
          className="h-12 w-full min-w-0 bg-transparent text-[15px] outline-none placeholder:text-subtle"
        />
      </label>

      <div role="group" aria-label="Food category" className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:px-0">
        {categories.map((c) => {
          const on = cat === c;
          return (
            <button
              key={c}
              type="button"
              aria-pressed={on}
              onClick={() => setCat(c)}
              className={cn(
                "h-9 shrink-0 rounded-full border px-4 text-sm font-medium transition-colors",
                on ? "border-navy bg-navy text-on-navy dark:border-blue dark:bg-blue-soft dark:text-blue" : "border-border bg-surface text-muted hover:border-border-strong hover:text-text",
              )}
            >
              {c}
            </button>
          );
        })}
      </div>

      <div className="grid gap-6 lg:grid-cols-[15rem_minmax(0,1fr)]">
        <aside aria-label="Filters" className="h-fit space-y-4 rounded-2xl border border-border bg-surface p-4 lg:sticky lg:top-32">
          <div className="flex items-center justify-between">
            <p className="font-display text-sm font-bold">Filters</p>
            <button type="button" className="text-xs font-semibold text-brand hover:underline" onClick={reset}>
              Reset
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            {QUICK.map((t) => {
              const on = quick.includes(t);
              return (
                <button
                  key={t}
                  type="button"
                  aria-pressed={on}
                  onClick={() => setQuick((prev) => (on ? prev.filter((x) => x !== t) : [...prev, t]))}
                  className={cn(
                    "h-8 rounded-full border px-3 text-xs font-medium transition-colors",
                    on ? "border-brand bg-brand-soft text-brand" : "border-border bg-surface text-muted hover:border-border-strong hover:text-text",
                  )}
                >
                  {t}
                </button>
              );
            })}
          </div>
          {vendors && vendors.length > 0 && (
            // On phones the canteen picker above already does this, so the long list stays out of the way.
            <div className="hidden border-t border-border pt-4 text-xs lg:block">
              <p className="mb-2 font-semibold text-muted">Live queues</p>
              <ul className="space-y-0.5">
                {vendors.map((v) => (
                  <li key={v.id}>
                    <button
                      type="button"
                      onClick={() => choose(v.id)}
                      aria-pressed={v.id === canteenId}
                      className={cn(
                        "flex w-full justify-between gap-2 rounded-md px-1.5 py-1 text-left transition-colors hover:bg-surface-2",
                        v.id === canteenId && "bg-surface-2 font-semibold",
                      )}
                    >
                      <span className="truncate">{v.name}</span>
                      <span className={cn("num shrink-0 font-medium", !v.openNow ? "text-subtle" : v.queue > 10 ? "text-warn" : "text-brand")}>
                        {v.openNow ? `${v.queue} waiting` : "closed"}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </aside>
        <div className="min-w-0">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-muted" aria-live="polite">
              {loading
                ? "Loading meals…"
                : canteen
                  ? `${items.length} of ${scoped.length} meals at ${canteen.name}`
                  : `${items.length} meals near your campus · ${openCount} of ${vendors?.length ?? 0} canteens open`}
            </p>
            <label className="flex items-center gap-2 text-sm text-muted">
              Sort
              <select
                className="field !min-h-9 !w-auto !py-1.5 text-sm"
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
          {canteen && !canteen.openNow && (
            <p className="mb-4 rounded-xl border border-border bg-surface-2 px-4 py-2.5 text-sm text-muted">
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
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {items.map((m) => (
                <FoodCard
                  key={m.id}
                  item={m}
                  href={`${itemHrefBase}/${m.id}`}
                  vendorName={vendorById.get(m.vendorId)?.name}
                  onAdd={() => quickAdd(m)}
                />
              ))}
              {loading && Array.from({ length: 6 }).map((_, i) => <div key={i} className="skeleton h-80 rounded-2xl" />)}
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
          {favourite && (
            <Card tone="muted" className="mt-8 flex flex-wrap items-center justify-between gap-3">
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
      </div>
    </div>
  );
}
