"use client";

import { anyLive } from "@/lib/api/client";
import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button, buttonClass } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { StatCard } from "@/components/ui/StatCard";
import { getCafeteriaAnalytics, mins, pct } from "@/lib/api/analytics";
import { getMyVendor, getVendorStats, incomingOrders, listMyMenu, lowStockAt, updateMyVendor, type StatsRange } from "@/lib/api/cafeteria";
import { listReviews } from "@/lib/api/menu";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { closesAtMinutes, hoursText, LATEST_CLOSE, opensAtMinutes, to24h, toMinutes } from "@/lib/hours";
import type { Vendor } from "@/lib/types";
import { formatRs, timeAgo } from "@/lib/utils";
import Image from "next/image";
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
          <div className="w-full rounded-t-md bg-brand transition-[filter] group-hover:brightness-110" style={{ height: `${Math.max(2, (p.v / max) * 100)}%` }} />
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
    <Card className="mb-6">
      <h2 className="font-bold">Opening hours</h2>
      <p className="mt-1 text-sm text-muted">
        Today: {hoursText(opensAtMinutes(vendor.opensAt))} to {hoursText(closesAtMinutes(vendor.closesAt))}. Every cafeteria
        must close by {LATEST_CLOSE}. Customers can&apos;t book a slot outside these hours.
      </p>
      <div className="mt-3 flex flex-wrap items-end gap-3">
        <label className="text-sm">
          Opens
          <input type="time" className="field mt-1 block" value={opens} onChange={(e) => setOpens(e.target.value)} />
        </label>
        <label className="text-sm">
          Closes
          <input type="time" className="field mt-1 block" value={closes} max="20:00" onChange={(e) => setCloses(e.target.value)} />
        </label>
        <Button
          size="sm"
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
    </Card>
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

  return (
    <div>
      <PageIntro
        crumb="Cafeteria / Dashboard & Analytics"
        title="A fresh view of your kitchen."
        subtitle={`${vendor?.name ?? "Your cafeteria"} only · Approved operator · ${anyLive() ? "Live activity" : "Live demo activity"}`}
      />
      <div className="mb-6 flex flex-wrap items-center gap-2">
        {RANGES.map((r) => (
          <Button key={r.id} size="sm" variant={range === r.id ? "primary" : "outline"} onClick={() => setRange(r.id)}>
            {r.label}
          </Button>
        ))}
        {vendor && (
          <Button
            size="sm"
            variant={(vendor.acceptingOrders ?? vendor.openNow) ? "soft" : "danger"}
            className="ml-auto"
            disabled={toggle.busy === "open"}
            onClick={() =>
              void toggle.run("open", () => updateMyVendor({ openNow: !(vendor.acceptingOrders ?? vendor.openNow) }))
            }
          >
            {(vendor.acceptingOrders ?? vendor.openNow)
              ? vendor.closedForToday
                ? `Past ${vendor.closesAt} · pre-orders only · tap to close`
                : vendor.notOpenYet
                  ? `Opens ${vendor.opensAt} · tap to close`
                  : "Open · tap to close"
              : "Closed · tap to open"}
          </Button>
        )}
      </div>
      {vendor && <HoursEditor key={`${vendor.opensAt}-${vendor.closesAt}`} vendor={vendor} onSaved={reloadVendor} />}
      <div className="grid gap-4 md:grid-cols-3">
        <StatCard label={`Meal sales · ${rangeLabel}`} value={formatRs(stats?.sales ?? 0)} hint={`Only ${vendor?.name ?? "your stall"} · before fees`} />
        <StatCard
          label="Completed orders"
          value={String(stats?.completed ?? 0)}
          hint={`${stats?.total ?? 0} total · ${stats?.active ?? 0} active now · ${stats?.cancelled ?? 0} cancelled`}
        />
        <StatCard
          label="Average food rating"
          value={stats?.reviewCount ? `${stats.rating.toFixed(1)} / 5` : "—"}
          hint={`${stats?.reviewCount ?? 0} reviews`}
        />
      </div>
      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="font-bold">Peak times · {rangeLabel}</h2>
          <Bars data={(stats?.byHour ?? []).map((p) => ({ k: `${p.hour}h`, v: p.value }))} label={(v) => `${v} orders`} />
        </Card>
        <Card>
          <h2 className="font-bold">Revenue trend · last 7 days</h2>
          <Bars data={(stats?.byDay ?? []).map((p) => ({ k: p.d, v: p.v }))} label={(v) => formatRs(v)} />
        </Card>
        <Card>
          <h2 className="font-bold">Bestsellers · {rangeLabel}</h2>
          <div className="mt-4 space-y-4">
            {(stats?.bestsellers ?? []).length === 0 && <p className="text-sm text-muted">No sales in this period yet.</p>}
            {(stats?.bestsellers ?? []).map((m) => (
              <div key={m.itemId} className="flex gap-3">
                <div className="relative h-14 w-14 shrink-0 overflow-hidden rounded-xl">
                  <Image src={m.image} alt="" fill sizes="56px" className="object-cover" />
                </div>
                <div>
                  <p className="font-semibold">{m.name}</p>
                  <p className="text-sm text-muted">
                    {m.qty} sold · {formatRs(m.price)} · {m.stock} available
                  </p>
                </div>
              </div>
            ))}
          </div>
        </Card>
        <Card>
          <h2 className="font-bold">Stock & operational alerts</h2>
          <div className="-mx-1 overflow-x-auto px-1">
          <table className="mt-3 w-full text-left text-sm">
            <thead className="text-muted">
              <tr>
                <th className="py-2 font-medium">Item</th>
                <th className="font-medium">Stock</th>
                <th className="font-medium">Availability</th>
              </tr>
            </thead>
            <tbody>
              {menu && lowStock.length === 0 && (
                <tr className="border-t border-border">
                  <td colSpan={3} className="py-2 text-muted">
                    Every item is above its low-stock alert.
                  </td>
                </tr>
              )}
              {lowStock.slice(0, 6).map((i) => (
                <tr key={i.id} className="border-t border-border">
                  <td className="py-2">{i.name}</td>
                  <td className={i.stock === 0 ? "font-semibold text-danger" : "font-semibold text-warn"}>{i.stock}</td>
                  <td>{i.stock === 0 ? (i.available ? "Sold out" : "Sold out · hidden") : !i.available ? "Low · hidden" : "Low"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
          {lowStock.length > 0 && (
            <p className="note-warn mt-3 rounded-xl px-3 py-2 text-sm">
              {lowStock.length} item{lowStock.length === 1 ? " is" : "s are"} low or sold out. Restock before the lunch rush.
            </p>
          )}
          <Link href="/cafeteria/menu" className={buttonClass({ variant: "soft", size: "sm", className: "mt-3" })}>Menu Management & Inventory</Link>
        </Card>
        <Card>
          <h2 className="font-bold">Order queue</h2>
          <Badge tone={live.some((o) => o.status === "placed") ? "warn" : "soft"} className="mt-2">
            {live.length} active orders · {live.filter((o) => o.status === "placed").length} new
          </Badge>
          <ul className="mt-3 space-y-2 text-sm">
            {live.length === 0 && <li className="text-muted">No active tickets.</li>}
            {live.slice(0, 6).map((o) => (
              <li key={o.id}>
                <span className="font-semibold">{o.id}</span> · {o.items[0]?.name}
                {o.items.length > 1 ? ` +${o.items.length - 1}` : ""} · {o.fulfillment} · {o.status.replaceAll("_", " ")} ·{" "}
                <span className="text-muted">{timeAgo(o.createdAt)}</span>
              </li>
            ))}
          </ul>
          <Link href="/cafeteria/orders" className={buttonClass({ className: "mt-4" })}>Open orders</Link>
        </Card>
        {insight && (
          <Card>
            <h2 className="font-bold">Kitchen performance · {rangeLabel}</h2>
            <ul className="mt-3 space-y-2 text-sm">
              <li className="flex justify-between gap-2"><span>Placed to accepted</span><span className="text-muted">{mins(insight.kitchen.avgAcceptMinutes)}</span></li>
              <li className="flex justify-between gap-2">
                <span>Prep time</span>
                <span className="text-muted">
                  {mins(insight.kitchen.avgPrepMinutes)} · {pct(insight.kitchen.withinQuotedRate)} within your estimate
                </span>
              </li>
              <li className="flex justify-between gap-2">
                <span>Waste</span>
                <span className="text-muted">
                  {insight.stock.wasted} portions · {pct(insight.stock.wasteRate)} of sold + wasted
                </span>
              </li>
              <li className="flex justify-between gap-2"><span>Busiest</span><span className="text-muted">{insight.busiest.peakDay ? `${insight.busiest.peakDay}s around ${insight.busiest.peakHour}:00` : "—"}</span></li>
            </ul>
            <div className="-mx-1 overflow-x-auto px-1">
            <table className="mt-4 w-full text-left text-sm">
              <thead className="text-muted">
                <tr>
                  <th className="py-2 font-medium">Item</th>
                  <th className="font-medium">Sold</th>
                  <th className="font-medium">Wasted</th>
                  <th className="font-medium">Sell-through</th>
                </tr>
              </thead>
              <tbody>
                {insight.stock.items.slice(0, 5).map((i) => (
                  <tr key={i.itemId} className="border-t border-border">
                    <td className="py-2">{i.name}</td>
                    <td>{i.sold}</td>
                    <td>{i.wasted}</td>
                    <td>{pct(i.sellThrough)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          </Card>
        )}
        <Card>
          <h2 className="font-bold">Ratings & feedback</h2>
          <p className="mt-2 text-sm">
            {stats?.reviewCount ? `Food ${stats.rating.toFixed(1)} · ${stats.reviewCount} reviews` : "No reviews yet"}
          </p>
          {insight && (
            <p className="mt-1 text-sm text-muted">
              Cleanliness {insight.ratings.cleanliness.average ? `${insight.ratings.cleanliness.average}★ (${insight.ratings.cleanliness.count})` : "—"} ·
              Delivery {insight.ratings.delivery.average ? `${insight.ratings.delivery.average}★ (${insight.ratings.delivery.count})` : "—"} · {rangeLabel}
            </p>
          )}
          {myReviews.slice(0, 3).map((r) => (
            <p key={r.id} className="mt-3 text-sm text-muted">
              “{r.body}” — {r.author}, {r.rating}★
            </p>
          ))}
          <Link href="/cafeteria/reviews" className={buttonClass({ variant: "soft", size: "sm", className: "mt-4" })}>All reviews</Link>
        </Card>
      </div>
    </div>
  );
}
