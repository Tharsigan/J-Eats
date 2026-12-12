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
import { Search } from "lucide-react";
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

export function ExploreFood({
  itemHrefBase = "/food",
  initialQuery = "",
  initialCategory = "All food",
}: {
  itemHrefBase?: string;
  initialQuery?: string;
  initialCategory?: string;
}) {
  const add = useCartStore((s) => s.add);
  const lines = useCartStore((s) => s.lines);
  const toast = useNotifyStore((s) => s.push);
  const { data: menu, loading } = useApi(listMenu);
  const { data: vendors } = useApi(listVendors);
  const [q, setQ] = useState(initialQuery);
  const [cat, setCat] = useState(CATEGORIES.includes(initialCategory) ? initialCategory : "All food");
  const [vendor, setVendor] = useState("all");
  const [quick, setQuick] = useState<Quick[]>([]);
  const [sort, setSort] = useState<SortKey>("popular");

  const vendorById = useMemo(() => new Map((vendors ?? []).map((v) => [v.id, v])), [vendors]);

  const items = useMemo(() => {
    const list = (menu ?? []).filter((m) => {
      const v = vendorById.get(m.vendorId);
      const hay = `${m.name} ${m.category} ${m.tags.join(" ")} ${v?.name ?? ""}`.toLowerCase();
      if (!hay.includes(q.trim().toLowerCase())) return false;
      if (!matchesCategory(m, cat)) return false;
      if (vendor !== "all" && m.vendorId !== vendor) return false;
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
    if (sort === "popular") sorted.sort((a, b) => b.reviewCount - a.reviewCount);
    // Sold-out items sink to the bottom.
    return sorted.sort((a, b) => Number(a.stock === 0 || !a.available) - Number(b.stock === 0 || !b.available));
  }, [menu, q, cat, vendor, quick, sort, vendorById]);

  const favourite = (menu ?? []).find((m) => m.id === "m_open_chicken_rice") ?? (menu ?? []).find((m) => m.favourite);
  const openCount = (vendors ?? []).filter((v) => v.openNow).length;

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
    setVendor("all");
    setQuick([]);
    setSort("popular");
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow">Your next good bite</p>
          <h1 className="mt-2 text-[1.875rem] font-bold sm:text-[2.25rem]">Explore Food</h1>
          <p className="mt-1.5 text-muted">Campus classics. Nearby favourites. All in one place.</p>
        </div>
      </div>
      <label className="flex items-center gap-3 rounded-xl border border-border-strong bg-surface px-4 shadow-[var(--shadow)] transition-[border-color,box-shadow] focus-within:border-brand focus-within:shadow-[0_0_0_3px_color-mix(in_srgb,var(--brand)_20%,transparent)]">
        <Search aria-hidden className="h-4 w-4 shrink-0 text-muted" />
        <span className="sr-only">Search food</span>
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search for meals, cafeterias, or food vendors"
          className="h-12 w-full bg-transparent text-[15px] outline-none placeholder:text-subtle"
        />
      </label>

      <div role="group" aria-label="Food category" className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 sm:mx-0 sm:flex-wrap sm:px-0">
        {CATEGORIES.map((c) => {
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
        <aside aria-label="Filters" className="h-fit space-y-5 rounded-2xl border border-border bg-surface p-4 lg:sticky lg:top-32">
          <div className="flex items-center justify-between">
            <p className="font-display text-sm font-bold">Filters</p>
            <button type="button" className="text-xs font-semibold text-brand hover:underline" onClick={reset}>
              Reset
            </button>
          </div>
          <label className="block">
            <span className="mb-1.5 block text-xs font-semibold text-muted">Vendor</span>
            <select className="field" value={vendor} onChange={(e) => setVendor(e.target.value)}>
              <option value="all">All vendors</option>
              {(vendors ?? []).map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                  {v.openNow ? "" : " (closed)"}
                </option>
              ))}
            </select>
          </label>
          {vendors && (
            <div className="border-t border-border pt-4 text-xs">
              <p className="mb-2 font-semibold text-muted">Live queues</p>
              <ul className="space-y-1.5">
                {vendors.map((v) => (
                  <li key={v.id} className="flex justify-between gap-2">
                    <span className="truncate">{v.name}</span>
                    <span className={cn("num shrink-0 font-medium", !v.openNow ? "text-subtle" : v.queue > 10 ? "text-warn" : "text-brand")}>
                      {v.openNow ? `${v.queue} waiting` : "closed"}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </aside>
        <div className="min-w-0">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-muted" aria-live="polite">
              {loading ? "Loading meals…" : `${items.length} meals near your campus · ${openCount} of ${vendors?.length ?? 0} vendors open`}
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
          <div className="mt-5 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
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
          {!loading && items.length === 0 && (
            <div className="mt-4 rounded-2xl border border-dashed border-border-strong px-6 py-12 text-center">
              <p className="font-display font-bold">No meals match these filters.</p>
              <p className="mt-1 text-sm text-muted">Try another category or clear the quick filters.</p>
              <Button variant="outline" size="sm" className="mt-4" onClick={reset}>
                Clear filters
              </Button>
            </div>
          )}
          <Card tone="muted" className="mt-8 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm">
              Not sure what to order? Try the Campus Chicken Rice & Curry. It&apos;s a student favourite for a reason.
            </p>
            {favourite && (
              <Link href={`${itemHrefBase}/${favourite.id}`} className={buttonClass({ variant: "soft", size: "sm" })}>
                View campus favourite
              </Link>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
