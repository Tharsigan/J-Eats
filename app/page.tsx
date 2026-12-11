"use client";

import { MarketingShell } from "@/components/layout/MarketingShell";
import { FoodCard } from "@/components/food/FoodCard";
import { Button, buttonClass } from "@/components/ui/Button";
import { Card, SectionHeader } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { formatRs } from "@/lib/utils";
import entrance from "@/public/images/campus/entrance.jpg";
import { listMenu, listVendors } from "@/lib/api/menu";
import { useApi } from "@/lib/hooks/useApi";
import { useCartStore } from "@/lib/stores/cart";
import { useNotifyStore } from "@/lib/stores/notifications";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ArrowRight, Bike, Clock, MapPin, Search, ShieldCheck, Star, Store, UtensilsCrossed } from "lucide-react";
import Image from "next/image";
import Link from "next/link";

const CATS = [
  { name: "Rice & Curry", img: "https://images.unsplash.com/photo-1585937421612-70a008356fbe?auto=format&fit=crop&w=400&q=80" },
  { name: "Burgers", img: "https://images.unsplash.com/photo-1568901346375-23c9450c58cd?auto=format&fit=crop&w=400&q=80" },
  { name: "Pizza", img: "https://images.unsplash.com/photo-1574071318508-1cdbab80d002?auto=format&fit=crop&w=400&q=80" },
  { name: "Snacks", img: "https://images.unsplash.com/photo-1626700051175-6818013e1d4f?auto=format&fit=crop&w=400&q=80" },
  { name: "Drinks", img: "https://images.unsplash.com/photo-1542990253-0b8be3adc3d8?auto=format&fit=crop&w=400&q=80" },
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
  const loadError = menuError || vendorsError;
  const menu = liveMenu ?? [];
  const vendors = liveVendors ?? [];
  const featured = menu.filter((m) => m.available).slice(0, 4);
  const [q, setQ] = useState("");
  const item = (id: string) => menu.find((m) => m.id === id);
  const stock = (id: string) => (liveMenu ? (item(id)?.stock ?? 0) : "–");
  const totalStock = liveMenu ? menu.filter((m) => m.available).reduce((n, m) => n + m.stock, 0) : "–";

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
  const hero = featured[0];
  const openVendors = liveVendors ? vendors.filter((v) => v.openNow).length : null;
  // A real dish from each cafeteria's own menu stands in for its photo.
  const vendorPhoto = (vendorId: string) =>
    menu.find((m) => m.vendorId === vendorId && m.available)?.image ?? menu.find((m) => m.vendorId === vendorId)?.image;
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
      {/* Hero: the university's own entrance, with the food in front of it. */}
      <section className="relative isolate overflow-hidden bg-navy text-white">
        <Image
          src={entrance}
          alt=""
          fill
          priority
          sizes="100vw"
          placeholder="blur"
          className="-z-20 object-cover object-[50%_42%]"
        />
        <div
          aria-hidden
          className="absolute inset-0 -z-10 bg-[linear-gradient(90deg,rgba(9,22,50,0.94)_0%,rgba(9,22,50,0.84)_38%,rgba(9,22,50,0.45)_70%,rgba(9,22,50,0.25)_100%)] dark:bg-[linear-gradient(90deg,rgba(7,16,31,0.96)_0%,rgba(7,16,31,0.88)_40%,rgba(7,16,31,0.55)_75%,rgba(7,16,31,0.4)_100%)]"
        />
        <div aria-hidden className="absolute inset-x-0 bottom-0 -z-10 h-24 bg-gradient-to-t from-[rgba(9,22,50,0.6)] to-transparent" />
        <div className="mx-auto grid max-w-7xl items-center gap-10 px-4 py-14 sm:py-20 lg:grid-cols-[1.15fr_0.85fr] lg:px-6 lg:py-24">
          <div className="max-w-xl">
            <p className="eyebrow !text-[#8fe3a8]">University of Sri Jayewardenepura · Campus food</p>
            <h1 className="mt-4 text-[2.5rem] font-extrabold leading-[1.05] text-white sm:text-[3.25rem]">
              Your next campus meal <span className="text-[#8fe3a8]">starts here.</span>
            </h1>
            <p className="mt-5 max-w-md text-base leading-relaxed text-white/80">
              Order from the cafeterias you walk past every day. Pick it up between lectures, or have a fellow student bring it to you.
            </p>
            <form
              role="search"
              className="mt-8 flex flex-col gap-2 rounded-xl bg-white p-1.5 shadow-[0_18px_40px_-18px_rgba(0,0,0,0.6)] sm:flex-row dark:bg-surface"
              onSubmit={(e) => {
                e.preventDefault();
                router.push(searchHref);
              }}
            >
              <label className="flex min-w-0 flex-1 items-center gap-2.5 px-3 text-sm text-[#0f1d3a] dark:text-text">
                <Search aria-hidden className="h-4 w-4 shrink-0 text-[#56617a] dark:text-muted" />
                <span className="sr-only">Search food</span>
                <input
                  className="h-11 w-full bg-transparent outline-none placeholder:text-[#7d869a]"
                  placeholder="Search for meals, cafeterias, or food vendors"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                />
              </label>
              <button type="submit" className={buttonClass({ size: "lg", className: "h-11" })}>
                Order Now
              </button>
            </form>
            <ul className="mt-6 flex flex-wrap gap-x-6 gap-y-2 text-sm text-white/75">
              <li className="inline-flex items-center gap-2">
                <Bike aria-hidden className="h-4 w-4 text-[#8fe3a8]" /> Campus delivery
              </li>
              <li className="inline-flex items-center gap-2">
                <Store aria-hidden className="h-4 w-4 text-[#8fe3a8]" /> Pickup at the counter
              </li>
              <li className="inline-flex items-center gap-2">
                <ShieldCheck aria-hidden className="h-4 w-4 text-[#8fe3a8]" /> Secure payments
              </li>
            </ul>
          </div>

          {hero && (
            <Link
              href={`/food/${hero.id}`}
              className="group relative mx-auto hidden w-full max-w-sm overflow-hidden rounded-2xl bg-surface text-text shadow-[0_30px_60px_-24px_rgba(0,0,0,0.7)] ring-1 ring-white/10 lg:block"
            >
              <div className="media-zoom relative aspect-[4/3] overflow-hidden">
                <Image src={hero.image} alt={hero.name} fill sizes="384px" className="object-cover" priority />
                <span className="absolute left-3 top-3 rounded-md bg-white/95 px-2 py-0.5 text-xs font-semibold text-[#0f1d3a]">
                  Campus favourite
                </span>
              </div>
              <div className="flex items-end justify-between gap-3 p-4">
                <div className="min-w-0">
                  <p className="truncate font-display font-bold">{hero.name}</p>
                  <p className="mt-0.5 flex items-center gap-1.5 text-xs text-muted">
                    {vendors.find((v) => v.id === hero.vendorId)?.name}
                    <span aria-hidden>·</span>
                    <Star aria-hidden className="h-3 w-3 fill-star text-star" /> {hero.rating.toFixed(1)}
                  </p>
                </div>
                <p className="num shrink-0 font-display text-lg font-bold">{formatRs(hero.price)}</p>
              </div>
            </Link>
          )}
        </div>
      </section>

      <div className="mx-auto max-w-7xl px-4 lg:px-6">
        {loadError && <p className="note-danger mt-8 rounded-lg px-3 py-2 text-sm">Could not load the menu: {loadError}</p>}

        {/* Live availability, straight from the menu. */}
        <dl className="relative z-10 -mt-8 grid overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow-raised)] sm:grid-cols-3">
          <div className="border-b border-border p-5 sm:border-b-0 sm:border-r">
            <dt className="text-sm text-muted">
              Meals available across {openVendors ?? "–"} open vendors
            </dt>
            <dd className="num mt-1 font-display text-3xl font-bold">{totalStock}</dd>
          </div>
          <div className="border-b border-border p-5 sm:border-b-0 sm:border-r">
            <dt className="text-sm text-muted">{item("m_rice_curry")?.name ?? "Campus Chicken Rice & Curry"} available</dt>
            <dd className="num mt-1 font-display text-3xl font-bold">{stock("m_rice_curry")}</dd>
          </div>
          <div className="p-5">
            <dt className="text-sm text-muted">{item("m_burger")?.name ?? "Crispy Chicken Burger"} available</dt>
            <dd className="num mt-1 font-display text-3xl font-bold">{stock("m_burger")}</dd>
          </div>
        </dl>

        <section className="mt-16" aria-labelledby="cravings">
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

        <section className="mt-16" aria-labelledby="favourites">
          <SectionHeader
            title={<span id="favourites">The campus favourites</span>}
            description="Live stock for each meal. Ordering follows availability."
            action={
              <Link href="/explore" className="inline-flex items-center gap-1 text-sm font-semibold text-brand hover:underline">
                Explore all food <ArrowRight aria-hidden className="h-4 w-4" />
              </Link>
            }
          />
          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {featured.map((m) => (
              <FoodCard
                key={m.id}
                item={m}
                vendorName={vendors.find((v) => v.id === m.vendorId)?.name}
                onAdd={() => {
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
                }}
              />
            ))}
            {!liveMenu && !loadError && Array.from({ length: 4 }).map((_, i) => <div key={i} className="skeleton h-80 rounded-2xl" />)}
          </div>
        </section>

        <section className="mt-16" aria-labelledby="cafeterias">
          <SectionHeader
            title={<span id="cafeterias">Good food, close to class</span>}
            description="Meet the university cafeterias that keep your day going."
          />
          <ul className="mt-6 grid gap-4 md:grid-cols-3">
            {vendors.slice(0, 3).map((v) => {
              const photo = vendorPhoto(v.id);
              return (
                <li key={v.id}>
                  <Link
                    href={`/explore?q=${encodeURIComponent(v.name)}`}
                    className="media-zoom group flex h-full flex-col overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow)] transition-shadow hover:shadow-[var(--shadow-raised)]"
                  >
                    <div className="relative h-40 overflow-hidden bg-surface-2">
                      {photo && <Image src={photo} alt="" fill sizes="(min-width: 768px) 33vw, 100vw" className="object-cover" />}
                    </div>
                    <div className="flex flex-1 flex-col p-4">
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="font-bold">{v.name}</h3>
                        <Badge tone={v.openNow ? "soft" : "muted"} dot={v.openNow}>
                          {v.openNow ? "Open now" : "Closed"}
                        </Badge>
                      </div>
                      <p className="mt-1 inline-flex items-center gap-1.5 text-sm text-muted">
                        <MapPin aria-hidden className="h-3.5 w-3.5" /> {v.location}
                      </p>
                      <p className="mt-3 text-xs text-muted">Closes at {v.closesAt}</p>
                    </div>
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>

        <section className="mt-16 grid gap-4 md:grid-cols-2">
          <Card tone="muted" className="relative overflow-hidden p-6 sm:p-7">
            <p className="eyebrow">Student-sized prices</p>
            <h3 className="mt-2 text-xl font-bold sm:text-2xl">Your first bite is on us.</h3>
            <p className="mt-2 text-sm text-muted">Take 20% off your first order up to Rs. 350.</p>
            <Button variant="primary" className="mt-5" size="sm" onClick={() => savePromo("FIRSTBITE")}>
              Use FIRSTBITE
            </Button>
          </Card>
          <Card tone="navy" className="relative overflow-hidden p-6 sm:p-7">
            <p className="eyebrow !text-[#8fe3a8]">For groups</p>
            <h3 className="mt-2 text-xl font-bold text-white sm:text-2xl">Lunch crew? Sorted.</h3>
            <p className="mt-2 text-sm text-white/70">Free delivery on orders over Rs. 1,500.</p>
            <button
              type="button"
              className="mt-5 inline-flex h-9 items-center rounded-lg bg-white px-3.5 text-[13px] font-semibold text-[#0d1f45] transition-colors hover:bg-white/90"
              onClick={() => savePromo("CAMPUSCREW")}
            >
              Use CAMPUSCREW
            </button>
          </Card>
        </section>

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
