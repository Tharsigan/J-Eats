"use client";

import { MarketingShell } from "@/components/layout/MarketingShell";
import { JoeHomeCard } from "@/components/assistant/JoeHomeCard";
import { FoodCard } from "@/components/food/FoodCard";
import { Button, buttonClass } from "@/components/ui/Button";
import { Card, SectionHeader } from "@/components/ui/Card";
import { CampusWorldMap } from "@/components/map/CampusWorldMap";
import { CAMPUS_PLACES, canteenPhoto } from "@/lib/campus-map/places";
import { formatRs } from "@/lib/utils";
import entrance from "@/public/images/campus/entrance.jpg";
import { listMenu, listVendors } from "@/lib/api/menu";
import { listActivePromos } from "@/lib/api/finance";
import { useApi } from "@/lib/hooks/useApi";
import { useCartStore } from "@/lib/stores/cart";
import { useNotifyStore } from "@/lib/stores/notifications";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { ArrowRight, Bike, CalendarDays, ChevronRight, Clock, Map as MapIcon, Search, ShieldCheck, Utensils, UtensilsCrossed } from "lucide-react";
import Image from "next/image";
import Link from "next/link";

const CATS = [
  { name: "Rice & Curry", img: "https://images.unsplash.com/photo-1585937421612-70a008356fbe?auto=format&fit=crop&w=400&q=80" },
  { name: "Kottu", img: "/images/menu/chicken-kottu.jpg" },
  { name: "South Indian", img: "/images/menu/masala-dosa.jpg" },
  { name: "Snacks", img: "https://images.unsplash.com/photo-1626700051175-6818013e1d4f?auto=format&fit=crop&w=400&q=80" },
  { name: "Drinks", img: "https://images.unsplash.com/photo-1572490122747-3968b75cc699?auto=format&fit=crop&w=400&q=80" },
];

export default function Home() {
  const router = useRouter();
  const add = useCartStore((s) => s.add);
  const toast = useNotifyStore((s) => s.push);
  // Menu and vendors come from lib/api (Flask + MariaDB when live, the browser demo
  // database in mock mode). No fallback to bundled demo data: if the API fails,
  // the error is shown instead.
  const { data: liveMenu, error: menuError } = useApi(listMenu);
  const { data: liveVendors, error: vendorsError } = useApi(listVendors);
  // Promo offers are optional: if they fail to load, the section just stays hidden.
  const { data: livePromos } = useApi(listActivePromos);
  const promos = livePromos ?? [];
  const loadError = menuError || vendorsError;
  const menu = liveMenu ?? [];
  const vendors = liveVendors ?? [];
  const available = menu.filter((m) => m.available && m.stock > 0);
  // Most-reviewed dishes first: that is what "popular" means here, straight from the menu.
  const popular = [...available].sort((a, b) => b.reviewCount - a.reviewCount || b.rating - a.rating).slice(0, 3);
  const [q, setQ] = useState("");
  const totalStock = liveMenu ? available.reduce((n, m) => n + m.stock, 0) : null;

  function savePromo(code: string) {
    try {
      sessionStorage.setItem("jeats-promo", code);
    } catch {
      // storage unavailable
    }
    void navigator.clipboard?.writeText(code).catch(() => undefined);
    toast(`${code} saved`, "It will be pre-filled at checkout.");
  }

  const searchHref = `/explore${q.trim() ? `?q=${encodeURIComponent(q.trim())}` : ""}`;
  const hero = available.find((m) => m.favourite) ?? popular[0];
  const openVendors = liveVendors ? vendors.filter((v) => v.openNow).length : null;
  const addToCart = (m: (typeof menu)[number]) => {
    const result = add({
      itemId: m.id,
      vendorId: m.vendorId,
      name: m.name,
      image: m.image,
      unitPrice: m.price,
      quantity: 1,
      spice: "medium",
      notes: "",
      fulfillment: "pickup",
      slotId: null,
    });
    if (result === "added") toast("Added to cart", `1 × ${m.name}`);
  };
  // Each canteen tile shows the real photo of that canteen (the same Drive photos as the campus map).
  // A canteen with no photo yet falls back to a dish from its own menu.
  const usedPhotos = new Set<string>();
  const vendorPhoto = (vendorId: string) => {
    const real = canteenPhoto(vendorId);
    if (real) return real;
    const own = menu.filter((m) => m.vendorId === vendorId);
    const pick =
      own.find((m) => m.available && m.image.startsWith("/") && !usedPhotos.has(m.image)) ??
      own.find((m) => m.available) ??
      own[0];
    if (pick) usedPhotos.add(pick.image);
    return pick?.image;
  };
  // Map preview: the campus places, leaving off a canteen the vendors API no longer lists.
  const mapPlaces = useMemo(
    () => CAMPUS_PLACES.filter((p) => p.category !== "canteen" || !liveVendors || liveVendors.some((v) => v.id === p.vendorId)),
    [liveVendors],
  );
  // Category tiles use a dish from the live menu in that category when there is one.
  const catPhoto = (name: string, fallback: string) => {
    const n = name.toLowerCase();
    const hit = menu.find((m) => {
      const c = m.category.toLowerCase();
      if (name === "Drinks") return c === "cool down" || c === "drinks";
      if (name === "Snacks") return ["quick bite", "snacks"].includes(c);
      return c === n || m.name.toLowerCase().includes(n.replace(/s$/, ""));
    });
    return hit?.image ?? fallback;
  };

  return (
    <MarketingShell>
      {/* Hero: light paper, the university entrance as a faint watermark, the food front and centre. */}
      <section className="relative isolate overflow-hidden">
        <div
          aria-hidden
          className="pointer-events-none absolute inset-y-0 left-0 -z-10 w-full opacity-[0.13] [mask-composite:intersect] [mask-image:linear-gradient(90deg,#000_0%,#000_28%,transparent_62%),linear-gradient(180deg,#000_55%,transparent_100%)] lg:w-[62%] dark:opacity-[0.12]"
        >
          <Image src={entrance} alt="" fill priority sizes="62vw" className="object-cover object-[50%_40%] grayscale" />
          <div className="absolute inset-0 bg-brand mix-blend-color" />
        </div>
        <div className="mx-auto grid max-w-7xl items-center gap-8 px-4 pb-10 pt-8 lg:grid-cols-[1fr_1.05fr] lg:gap-10 lg:px-6 lg:pb-12 lg:pt-10">
          <div className="max-w-xl">
            <p className="flex items-center gap-3 text-xs font-bold uppercase tracking-[0.14em] text-brand">
              <span aria-hidden className="h-px w-5 bg-brand" />
              Good food, right on campus
              <span aria-hidden className="hidden h-px flex-1 bg-brand/60 sm:block" />
            </p>
            <h1 className="mt-4 text-[2.75rem] font-extrabold leading-[1.02] tracking-[-0.03em] text-navy sm:text-[3.75rem] lg:text-[4.25rem] dark:text-text">
              Your next <span className="text-brand">campus meal</span> starts here.
            </h1>
            <p className="mt-5 max-w-md text-[1.0625rem] leading-relaxed text-text/85">
              Discover meals from your favourite campus canteens, order ahead, and get it delivered.
            </p>
            <form
              role="search"
              className="mt-7 flex items-center gap-2 rounded-full border border-border bg-surface p-1.5 pl-5 shadow-[var(--shadow-raised)]"
              onSubmit={(e) => {
                e.preventDefault();
                router.push(searchHref);
              }}
            >
              <Search aria-hidden className="h-5 w-5 shrink-0 text-text/70" />
              <label className="min-w-0 flex-1">
                <span className="sr-only">Search food</span>
                <input
                  className="h-11 w-full bg-transparent text-[15px] outline-none placeholder:text-subtle"
                  placeholder="Search meals, canteens or cuisines"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                />
              </label>
              <button type="submit" className={buttonClass({ size: "lg", className: "h-11 px-5 sm:px-7" })}>
                <span className="hidden sm:inline">Explore food</span>
                <span className="sm:hidden">Explore</span>
                <ArrowRight aria-hidden className="h-4 w-4" />
              </button>
            </form>
            <ul className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-text/85">
              <li className="inline-flex items-center gap-2">
                <Bike aria-hidden className="h-4 w-4 text-brand" /> Campus delivery
              </li>
              <li aria-hidden className="hidden h-4 w-px bg-border-strong sm:block" />
              <li className="inline-flex items-center gap-2">
                <CalendarDays aria-hidden className="h-4 w-4 text-brand" /> Easy pre-orders
              </li>
              <li aria-hidden className="hidden h-4 w-px bg-border-strong sm:block" />
              <li className="inline-flex items-center gap-2">
                <ShieldCheck aria-hidden className="h-4 w-4 text-brand" /> Secure payments
              </li>
            </ul>
          </div>

          <div className="relative overflow-hidden rounded-3xl bg-surface-2 shadow-[var(--shadow-raised)]">
            <div className="relative aspect-[16/10] sm:aspect-[16/9.5]">
              {hero ? (
                <Link href={`/food/${hero.id}`} aria-label={`${hero.name}, ${formatRs(hero.price)}`} className="media-zoom absolute inset-0 block">
                  <Image src={hero.image} alt={hero.name} fill priority sizes="(min-width: 1024px) 52vw, 100vw" className="object-cover" />
                </Link>
              ) : (
                <div className="skeleton absolute inset-0 rounded-none" />
              )}
              <div aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 h-1/3 bg-gradient-to-t from-black/35 to-transparent" />
              <p className="absolute bottom-4 left-4 inline-flex items-center gap-3 rounded-full bg-navy/95 px-4 py-2 text-[13px] text-white shadow-lg">
                <span className="font-bold uppercase tracking-[0.06em]">Today&apos;s campus picks</span>
                <span className="inline-flex items-center gap-1.5 text-white/85">
                  <span aria-hidden className="h-2 w-2 rounded-full bg-[#45c46c]" />
                  {totalStock !== null ? `${totalStock} meals ready across ${openVendors} open canteens` : "Freshly listed"}
                </span>
              </p>
            </div>
          </div>
        </div>
      </section>

      <div className="mx-auto max-w-7xl px-4 lg:px-6">
        {loadError && <p className="note-danger mb-6 rounded-lg px-3 py-2 text-sm">Could not load the menu: {loadError}</p>}

        <JoeHomeCard />

        <section aria-labelledby="canteens">
          <SectionHeader
            title={<span id="canteens">Find your canteen</span>}
            action={
              vendors.length > 0 ? (
                <Link href="/explore" className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand hover:underline">
                  View all {vendors.length} canteens <ArrowRight aria-hidden className="h-4 w-4" />
                </Link>
              ) : undefined
            }
          />
          <ul className="mt-5 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {vendors.slice(0, 4).map((v) => {
              const photo = vendorPhoto(v.id);
              return (
                <li key={v.id}>
                  <Link
                    href={`/explore/${encodeURIComponent(v.id)}`}
                    className="media-zoom group relative block aspect-[16/7.5] overflow-hidden rounded-2xl bg-navy shadow-[var(--shadow)]"
                  >
                    {photo && <Image src={photo} alt="" fill sizes="(min-width: 1024px) 25vw, 50vw" className="object-cover" />}
                    <span aria-hidden className="absolute inset-0 bg-gradient-to-t from-[rgba(9,22,50,0.85)] via-[rgba(9,22,50,0.25)] to-transparent" />
                    <span className="absolute inset-x-0 bottom-0 flex items-center gap-3 p-3.5 text-white">
                      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white text-navy">
                        <Utensils aria-hidden className="h-4 w-4" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-display text-[1.0625rem] font-bold">{v.name}</span>
                        <span className="block truncate text-xs text-white/75">
                          {v.openNow ? "Open now" : "Closed"} · closes {v.closesAt}
                        </span>
                      </span>
                      <ChevronRight aria-hidden className="h-5 w-5 shrink-0 transition-transform group-hover:translate-x-0.5" />
                    </span>
                  </Link>
                </li>
              );
            })}
            {!liveVendors && !loadError && Array.from({ length: 4 }).map((_, i) => <li key={i} className="skeleton aspect-[16/7.5] rounded-2xl" />)}
          </ul>
        </section>

        <section className="mt-12" aria-labelledby="campus-map">
          <SectionHeader
            title={<span id="campus-map">Campus map</span>}
            action={
              <Link href="/customer/map" className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand hover:underline">
                View map <ArrowRight aria-hidden className="h-4 w-4" />
              </Link>
            }
          />
          <div className="relative mt-5 aspect-[8/3] overflow-hidden rounded-2xl bg-[#5f9a4f] shadow-[var(--shadow)] sm:aspect-[4/1]">
            <CampusWorldMap places={mapPlaces} preview />
            {/* The whole preview opens the full map (the button shows from sm up); the markers underneath are not interactive. */}
            <Link href="/customer/map" aria-label="Open the campus map" className="group absolute inset-0 z-10 rounded-2xl outline-none focus-visible:ring-4 focus-visible:ring-[var(--focus)]">
              <span className="absolute bottom-3 right-3 hidden items-center sm:inline-flex gap-2 rounded-full bg-white px-4 py-2.5 text-sm font-semibold text-navy shadow-[var(--shadow-raised)] transition-transform group-hover:-translate-y-0.5 sm:bottom-4 sm:right-4">
                <MapIcon aria-hidden className="h-4 w-4 text-brand" />
                View full campus map
                <ArrowRight aria-hidden className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
              </span>
            </Link>
          </div>
        </section>

        <section className="mt-12" aria-labelledby="popular">
          <SectionHeader
            title={<span id="popular">Popular on campus</span>}
            action={
              <Link href="/explore" className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand hover:underline">
                Explore all food <ArrowRight aria-hidden className="h-4 w-4" />
              </Link>
            }
          />
          <div className="mt-5 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {popular.map((m) => (
              <FoodCard
                key={m.id}
                layout="row"
                item={m}
                vendorName={vendors.find((v) => v.id === m.vendorId)?.name}
                onAdd={() => addToCart(m)}
              />
            ))}
            {!liveMenu && !loadError && Array.from({ length: 3 }).map((_, i) => <div key={i} className="skeleton h-44 rounded-2xl" />)}
          </div>
        </section>

        <section className="mt-12" aria-labelledby="cravings">
          <SectionHeader
            title={<span id="cravings">What are you craving?</span>}
            description="A proper meal or a quick pinch-me-up. You choose."
          />
          <ul className="mt-6 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            {CATS.map((c) => (
              <li key={c.name}>
                <Link
                  href={`/explore?cat=${encodeURIComponent(c.name)}`}
                  className="media-zoom group relative block aspect-[4/3] overflow-hidden rounded-xl bg-surface-2"
                >
                  <Image src={catPhoto(c.name, c.img)} alt="" fill sizes="(min-width: 1024px) 20vw, 50vw" className="object-cover" />
                  <span aria-hidden className="absolute inset-0 bg-gradient-to-t from-[rgba(9,22,50,0.78)] via-[rgba(9,22,50,0.1)] to-transparent" />
                  <span className="absolute inset-x-0 bottom-0 flex items-center justify-between p-3 font-display text-sm font-bold text-white">
                    {c.name}
                    <ArrowRight aria-hidden className="h-4 w-4 opacity-0 transition-opacity group-hover:opacity-100" />
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </section>

        {/* Offers: only codes a cafeteria created and pays for (J Eats runs none). No codes, no section. */}
        {promos.length > 0 && (
          <section className="mt-16" aria-labelledby="offers">
            <SectionHeader title={<span id="offers">Offers from campus cafeterias</span>} />
            <ul className="mt-6 grid gap-4 md:grid-cols-2">
              {promos.slice(0, 4).map((p, i) => {
                const navy = i % 2 === 1;
                const amount = p.kind === "percent" ? `${p.value}% off` : `${formatRs(p.value)} off`;
                const terms = [
                  p.maxDiscount ? `up to ${formatRs(p.maxDiscount)}` : "",
                  p.minSubtotal > 0 ? `on ${formatRs(p.minSubtotal)} or more` : "",
                  p.firstOrderOnly ? "first order only" : "",
                ].filter(Boolean);
                return (
                  <li key={p.code}>
                    <Card tone={navy ? "navy" : "muted"} className="relative h-full overflow-hidden p-6 sm:p-7">
                      <p className={navy ? "eyebrow !text-[#8fe3a8]" : "eyebrow"}>{p.vendorName}</p>
                      <h3 className={navy ? "mt-2 text-xl font-bold text-white sm:text-2xl" : "mt-2 text-xl font-bold sm:text-2xl"}>
                        {amount} {p.vendorName} food
                      </h3>
                      <p className={navy ? "mt-2 text-sm text-white/70" : "mt-2 text-sm text-muted"}>
                        {p.description}
                        {terms.length ? ` · ${terms.join(", ")}` : ""}
                      </p>
                      {navy ? (
                        <button
                          type="button"
                          className="mt-5 inline-flex h-9 items-center rounded-lg bg-white px-3.5 text-[13px] font-semibold text-[#0d1f45] transition-colors hover:bg-white/90"
                          onClick={() => savePromo(p.code)}
                        >
                          Use {p.code}
                        </button>
                      ) : (
                        <Button variant="primary" className="mt-5" size="sm" onClick={() => savePromo(p.code)}>
                          Use {p.code}
                        </Button>
                      )}
                    </Card>
                  </li>
                );
              })}
            </ul>
          </section>
        )}

        <section className="mt-16" aria-labelledby="how">
          <SectionHeader title={<span id="how">From craving to campus in three steps.</span>} />
          <ol className="mt-6 grid gap-px overflow-hidden rounded-2xl border border-border bg-border md:grid-cols-3">
            {[
              { icon: Search, t: "Find your favourite", d: "Browse campus cafeterias and nearby food vendors." },
              { icon: UtensilsCrossed, t: "Order & pay online", d: "Customise your meal and check out securely in a few clicks." },
              { icon: Clock, t: "Track every bite", d: "Follow your order from the kitchen to your campus doorstep." },
            ].map((s, i) => (
              <li key={s.t} className="bg-surface p-6">
                <div className="flex items-center gap-3">
                  <span className="num font-display text-sm font-bold text-subtle">0{i + 1}</span>
                  <s.icon aria-hidden className="h-5 w-5 text-brand" />
                </div>
                <h3 className="mt-4 font-bold">{s.t}</h3>
                <p className="mt-1 text-sm text-muted">{s.d}</p>
              </li>
            ))}
          </ol>
          <Link href="/explore" className={buttonClass({ size: "lg", className: "mt-8" })}>
            Find my next meal <ArrowRight aria-hidden className="h-4 w-4" />
          </Link>
        </section>
      </div>
    </MarketingShell>
  );
}
