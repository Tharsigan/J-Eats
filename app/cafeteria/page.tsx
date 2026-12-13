"use client";

import { anyLive } from "@/lib/api/client";
import { DashboardHero, HeroToggle } from "@/components/ui/DashboardHero";
import { EmptyState, Panel } from "@/components/ui/Panel";
import { SafeImage } from "@/components/ui/SafeImage";
import { OrderStatusBadge } from "@/components/orders/OrderStatusBadge";
import { ArrowRight, Banknote, BarChart3, BellRing, Bike, ChefHat, CircleCheck, ClipboardList, Clock, Flame, Gauge, MessageSquareQuote, PackageCheck, PackageX, Power, Star, TrendingUp, Trophy } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button, buttonClass } from "@/components/ui/Button";
import { StatCard } from "@/components/ui/StatCard";
import { getCafeteriaAnalytics, mins, pct } from "@/lib/api/analytics";
import { getMyVendor, getVendorStats, incomingOrders, listMyMenu, lowStockAt, updateMyVendor, type StatsRange } from "@/lib/api/cafeteria";
import { listReviews } from "@/lib/api/menu";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { closesAtMinutes, hoursText, LATEST_CLOSE, opensAtMinutes, to24h, toMinutes } from "@/lib/hours";
import type { Vendor } from "@/lib/types";
import { formatRs, timeAgo } from "@/lib/utils";
import Link from "next/link";
import { useState } from "react";

const RANGES: { id: StatsRange; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "week", label: "This week" },
  { id: "month", label: "This month" },
];

function Bars({ data, label }: { data: { k: string; v: number }[]; label: (v: number) => string }) {
  const max = Math.max(1, ...data.map((p) => p.v));
  return (
    <div className="mt-4 flex h-40 items-end gap-1 sm:gap-2">
      {data.map((p) => (
        <div key={p.k} className="group flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1" title={`${p.k}: ${label(p.v)}`}>
          <span className="text-[10px] text-muted opacity-0 transition group-hover:opacity-100">{label(p.v)}</span>
          <div className="w-full max-w-10 rounded-t-md bg-[linear-gradient(180deg,var(--brand),color-mix(in_srgb,var(--brand)_70%,var(--navy)))] transition-[filter] group-hover:brightness-110" style={{ height: `${Math.max(2, (p.v / max) * 100)}%` }} />
          <span className="text-[10px] text-muted">{p.k}</span>
        </div>
      ))}
    </div>
  );
}

/** Opening hours: the cafeteria admin picks them, but closing can't be later than 8:00 PM. */
function HoursEditor({ vendor, onSaved }: { vendor: Vendor; onSaved: () => void }) {
  const [opens, setOpens] = useState(to24h(opensAtMinutes(vendor.opensAt)));
  const [closes, setCloses] = useState(to24h(closesAtMinutes(vendor.closesAt)));
  const save = useAction();
  const late = (toMinutes(closes) ?? 0) > (toMinutes("20:00") ?? 0);
  return (
    <Panel title="Opening hours" icon={Clock}>
      <p className="text-sm text-muted">
        Today: {hoursText(opensAtMinutes(vendor.opensAt))} to {hoursText(closesAtMinutes(vendor.closesAt))}. Every cafeteria
        must close by {LATEST_CLOSE}. Customers can&apos;t book a slot outside these hours.
      </p>
      <div className="mt-3 flex flex-wrap items-end gap-3">
        <label className="text-sm font-semibold">
          Opens
          <input type="time" className="field mt-1 block w-36" value={opens} onChange={(e) => setOpens(e.target.value)} />
        </label>
        <label className="text-sm font-semibold">
          Closes
          <input type="time" className="field mt-1 block w-36" value={closes} max="20:00" onChange={(e) => setCloses(e.target.value)} />
        </label>
        <Button
          disabled={save.busy === "hours" || late}
          onClick={() =>
            void save
              .run("hours", () => updateMyVendor({ opensAt: opens, closesAt: closes }), (v) => `Saved: ${v.opensAt} to ${v.closesAt}.`)
              .then((v) => v && onSaved())
          }
        >
          {save.busy === "hours" ? "Saving…" : "Save hours"}
        </Button>
      </div>
      {late && <p className="mt-2 text-sm text-danger">Cafeterias must close by {LATEST_CLOSE}. Choose 8:00 PM or earlier.</p>}
      {save.error && <p className="mt-2 text-sm text-danger">{save.error}</p>}
      {save.message && <p className="mt-2 text-sm text-brand">{save.message}</p>}
    </Panel>
  );
}

export default function CafeteriaHome() {
  const [range, setRange] = useState<StatsRange>("today");
  const { data: vendor, reload: reloadVendor } = useApi(getMyVendor);
  const { data: stats } = useApi(() => getVendorStats(range), [range]);
  const { data: insight } = useApi(() => getCafeteriaAnalytics(range), [range]);
  const { data: menu } = useApi(listMyMenu);
  const { data: orders } = useApi(incomingOrders);
  const { data: reviews } = useApi(() => listReviews(), []);
  const toggle = useAction();

  const itemIds = new Set((menu ?? []).map((m) => m.id));
  const myReviews = (reviews ?? []).filter((r) => itemIds.has(r.itemId));
  const live = (orders ?? []).filter((o) => ["placed", "accepted", "preparing", "ready", "out_for_delivery"].includes(o.status));
  // Items at or below their own low-stock alert (sold out first), or hidden while sold out.
  const lowStock = [...(menu ?? [])].filter((m) => m.stock <= lowStockAt(m)).sort((a, b) => a.stock - b.stock);
  const rangeLabel = RANGES.find((r) => r.id === range)?.label.toLowerCase();

  const open = vendor ? (vendor.acceptingOrders ?? vendor.openNow) : false;
  const lane = (st: string) => live.filter((o) => o.status === st).length;

  return (
    <div>
      <DashboardHero
        eyebrow="Kitchen dashboard"
        title={vendor?.name ?? "A fresh view of your kitchen."}
        subtitle={`${vendor?.name ?? "Your cafeteria"} only · Approved operator · ${anyLive() ? "Live activity" : "Live demo activity"}`}
        actions={
          <div className="flex flex-col items-start gap-2 sm:items-end">
            {vendor && (
              <button
                type="button"
                disabled={toggle.busy === "open"}
                onClick={() => void toggle.run("open", () => updateMyVendor({ openNow: !open }))}
                className={`inline-flex h-10 items-center gap-2 rounded-full px-4 text-sm font-semibold transition-colors disabled:opacity-60 ${open ? "bg-[#45c46c] text-[#06200f] hover:bg-[#5dd282]" : "bg-[#f07a70] text-[#2a0705] hover:brightness-105"}`}
              >
                <Power aria-hidden className="h-4 w-4" />
                {open
                  ? vendor.closedForToday
                    ? `Past ${vendor.closesAt} · pre-orders only · tap to close`
                    : vendor.notOpenYet
                      ? `Opens ${vendor.opensAt} · tap to close`
                      : "Open · tap to close"
                  : "Closed · tap to open"}
              </button>
            )}
            <HeroToggle label="Period" value={range} options={RANGES.map((r) => ({ value: r.id, label: r.label }))} onChange={setRange} />
          </div>
        }
        stats={[
          { label: `Meal sales · ${rangeLabel}`, value: formatRs(stats?.sales ?? 0), hint: `Only ${vendor?.name ?? "your stall"} · before fees`, icon: Banknote },
          { label: "Completed orders", value: String(stats?.completed ?? 0), hint: `${stats?.total ?? 0} total · ${stats?.cancelled ?? 0} cancelled`, icon: CircleCheck },
          { label: "Active now", value: String(live.length), hint: `${lane("placed")} new waiting to be accepted`, icon: Flame },
          { label: "Average food rating", value: stats?.reviewCount ? `${stats.rating.toFixed(1)} / 5` : "—", hint: `${stats?.reviewCount ?? 0} reviews`, icon: Star },
        ]}
      />

      {/* Service lanes: where every live ticket is right now. */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard href="/cafeteria/orders" icon={BellRing} tone="warn" label="New" value={String(lane("placed"))} hint="Waiting to be accepted" />
        <StatCard href="/cafeteria/orders" icon={ChefHat} tone="info" label="Accepted & preparing" value={String(lane("accepted") + lane("preparing"))} hint="In the kitchen" />
        <StatCard href="/cafeteria/orders" icon={PackageCheck} tone="brand" label="Ready" value={String(lane("ready"))} hint="Waiting at the counter" />
        <StatCard href="/cafeteria/orders" icon={Bike} tone="default" label="Out for delivery" value={String(lane("out_for_delivery"))} hint="With a campus rider" />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="min-w-0 space-y-6">
          <Panel
            title="Order queue"
            description={`${live.length} active orders · ${lane("placed")} new`}
            icon={ClipboardList}
            flush
            actions={<Link href="/cafeteria/orders" className={buttonClass({ size: "sm" })}>Open orders <ArrowRight aria-hidden className="h-4 w-4" /></Link>}
          >
            {live.length === 0 ? (
              <EmptyState icon={ClipboardList} title="No active tickets">New orders show here as soon as customers place them.</EmptyState>
            ) : (
              <ul className="divide-y divide-border">
                {live.slice(0, 6).map((o) => (
                  <li key={o.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
                    <span className="font-display text-sm font-bold">{o.id}</span>
                    <span className="min-w-0 flex-1 truncate text-sm text-muted">
                      {o.items[0]?.name}
                      {o.items.length > 1 ? ` +${o.items.length - 1}` : ""} · <span className="capitalize">{o.fulfillment}</span>
                    </span>
                    <OrderStatusBadge status={o.status} />
                    <span className="w-20 text-right text-xs text-muted">{timeAgo(o.createdAt)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <div className="grid gap-6 lg:grid-cols-2">
            <Panel title={`Peak times · ${rangeLabel}`} icon={BarChart3}>
              <Bars data={(stats?.byHour ?? []).map((p) => ({ k: `${p.hour}h`, v: p.value }))} label={(v) => `${v} orders`} />
            </Panel>
            <Panel title="Revenue trend" description="Last 7 days" icon={TrendingUp}>
              <Bars data={(stats?.byDay ?? []).map((p) => ({ k: p.d, v: p.v }))} label={(v) => formatRs(v)} />
            </Panel>
          </div>
          <Panel title={`Bestsellers · ${rangeLabel}`} icon={Trophy}>
            {(stats?.bestsellers ?? []).length === 0 && <p className="text-sm text-muted">No sales in this period yet.</p>}
            <ul className="grid gap-3 sm:grid-cols-2">
              {(stats?.bestsellers ?? []).map((m, i) => (
                <li key={m.itemId} className="flex items-center gap-3 rounded-xl border border-border p-2.5">
                  <div className="relative h-14 w-14 shrink-0 overflow-hidden rounded-lg bg-surface-2">
                    <SafeImage src={m.image} alt="" fill sizes="56px" className="object-cover" />
                    <span className="absolute left-1 top-1 grid h-5 w-5 place-items-center rounded-full bg-navy text-[10px] font-bold text-white">{i + 1}</span>
                  </div>
                  <div className="min-w-0">
                    <p className="truncate font-semibold">{m.name}</p>
                    <p className="text-xs text-muted">
                      {m.qty} sold · {formatRs(m.price)} · {m.stock} available
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          </Panel>
          {insight && (
            <Panel title={`Kitchen performance · ${rangeLabel}`} icon={Gauge} flush>
              <dl className="grid gap-px border-b border-border bg-border sm:grid-cols-4">
                {[
                  { k: "Placed to accepted", v: mins(insight.kitchen.avgAcceptMinutes) },
                  { k: "Prep time", v: mins(insight.kitchen.avgPrepMinutes), h: `${pct(insight.kitchen.withinQuotedRate)} within your estimate` },
                  { k: "Waste", v: `${insight.stock.wasted} portions`, h: `${pct(insight.stock.wasteRate)} of sold + wasted` },
                  { k: "Busiest", v: insight.busiest.peakDay ? `${insight.busiest.peakDay}s` : "—", h: insight.busiest.peakDay ? `around ${insight.busiest.peakHour}:00` : undefined },
                ].map((x) => (
                  <div key={x.k} className="bg-surface px-5 py-4">
                    <dt className="text-xs font-medium text-muted">{x.k}</dt>
                    <dd className="num mt-1 font-display text-lg font-bold">{x.v}</dd>
                    {x.h && <dd className="text-xs text-muted">{x.h}</dd>}
                  </div>
                ))}
              </dl>
              <table className="table-flush w-full text-left text-sm">
                <thead>
                  <tr>
                    <th>Item</th>
                    <th>Sold</th>
                    <th>Wasted</th>
                    <th>Sell-through</th>
                  </tr>
                </thead>
                <tbody>
                  {insight.stock.items.slice(0, 5).map((i) => (
                    <tr key={i.itemId}>
                      <td className="font-medium">{i.name}</td>
                      <td className="num">{i.sold}</td>
                      <td className="num">{i.wasted}</td>
                      <td>
                        <span className="flex items-center gap-2">
                          <span className="h-1.5 w-16 overflow-hidden rounded-full bg-surface-2">
                            <span className="block h-full rounded-full bg-brand" style={{ width: `${Math.round(Math.min(1, i.sellThrough ?? 0) * 100)}%` }} />
                          </span>
                          <span className="num">{pct(i.sellThrough)}</span>
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          )}
        </div>

        <div className="min-w-0 space-y-6">
          {vendor && <HoursEditor key={`${vendor.opensAt}-${vendor.closesAt}`} vendor={vendor} onSaved={reloadVendor} />}
          <Panel
            title="Stock alerts"
            icon={PackageX}
            flush
            actions={lowStock.length > 0 ? <Badge tone="warn">{lowStock.length}</Badge> : <Badge tone="soft">All good</Badge>}
          >
            {menu && lowStock.length === 0 ? (
              <EmptyState icon={PackageCheck} title="Stock looks healthy" className="py-6">Every item is above its low-stock alert.</EmptyState>
            ) : (
              <ul className="divide-y divide-border">
                {lowStock.slice(0, 6).map((i) => (
                  <li key={i.id} className="flex items-center gap-3 px-5 py-3 text-sm">
                    <span className={`h-2 w-2 shrink-0 rounded-full ${i.stock === 0 ? "bg-danger" : "bg-warn"}`} aria-hidden />
                    <span className="min-w-0 flex-1 truncate font-medium">{i.name}</span>
                    <span className="text-xs text-muted">{i.stock === 0 ? (i.available ? "Sold out" : "Sold out · hidden") : !i.available ? "Low · hidden" : "Low"}</span>
                    <span className={`num w-8 text-right font-bold ${i.stock === 0 ? "text-danger" : "text-warn"}`}>{i.stock}</span>
                  </li>
                ))}
              </ul>
            )}
            <div className="border-t border-border px-5 py-3">
              {lowStock.length > 0 && (
                <p className="mb-2 text-xs text-warn">
                  {lowStock.length} item{lowStock.length === 1 ? " is" : "s are"} low or sold out. Restock before the lunch rush.
                </p>
              )}
              <Link href="/cafeteria/menu" className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand hover:underline">
                Menu Management & Inventory <ArrowRight aria-hidden className="h-4 w-4" />
              </Link>
            </div>
          </Panel>
          <Panel title="Ratings & feedback" icon={MessageSquareQuote}>
            <p className="flex items-baseline gap-2">
              <span className="num font-display text-3xl font-extrabold">{stats?.reviewCount ? stats.rating.toFixed(1) : "—"}</span>
              <span className="text-sm text-muted">{stats?.reviewCount ? `food · ${stats.reviewCount} reviews` : "No reviews yet"}</span>
            </p>
            {insight && (
              <p className="mt-1 text-xs text-muted">
                Cleanliness {insight.ratings.cleanliness.average ? `${insight.ratings.cleanliness.average}★ (${insight.ratings.cleanliness.count})` : "—"} ·
                Delivery {insight.ratings.delivery.average ? `${insight.ratings.delivery.average}★ (${insight.ratings.delivery.count})` : "—"} · {rangeLabel}
              </p>
            )}
            <ul className="mt-3 space-y-2">
              {myReviews.slice(0, 3).map((r) => (
                <li key={r.id} className="rounded-xl bg-surface-2 px-3 py-2.5 text-sm">
                  <p className="text-text/85">“{r.body}”</p>
                  <p className="mt-1 text-xs text-muted">
                    {r.author} · <span className="text-star">{"★".repeat(Math.round(r.rating))}</span>
                  </p>
                </li>
              ))}
            </ul>
            <Link href="/cafeteria/reviews" className={buttonClass({ variant: "outline", size: "sm", className: "mt-4" })}>All reviews</Link>
          </Panel>
        </div>
      </div>
    </div>
  );
}
