"use client";

import { JoeUsageCard } from "@/components/admin/JoeUsageCard";
import { PageIntro } from "@/components/layout/PageIntro";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { StatCard } from "@/components/ui/StatCard";
import { Bike, CircleX, Percent, Receipt, RotateCcw, ShoppingBag, Store, Users } from "lucide-react";
import { getPlatformStats } from "@/lib/api/admin";
import {
  downloadCsv,
  getCourierLeaderboard,
  getPlatformAnalytics,
  mins,
  pct,
  type CsvExport,
  type LeaderboardSort,
} from "@/lib/api/analytics";
import type { StatsRange } from "@/lib/api/cafeteria";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { formatRs, statusLabel } from "@/lib/utils";
import { useState } from "react";

export default function AnalyticsPage() {
  const [range, setRange] = useState<StatsRange>("week");
  const { data: s } = useApi(() => getPlatformStats(range), [range]);
  const { data: a } = useApi(() => getPlatformAnalytics(range), [range]);
  const [sort, setSort] = useState<LeaderboardSort>("deliveries");
  const { data: riders } = useApi(() => getCourierLeaderboard(range, sort), [range, sort]);
  const exporter = useAction();
  const trend = a?.trend ?? [];
  const tmax = Math.max(1, ...trend.map((d) => d.revenue));
  const imax = Math.max(1, ...(a?.topItems ?? []).map((i) => i.qty));
  const hours = s?.byHour ?? [];
  const max = Math.max(1, ...hours.map((p) => p.value));
  const vmax = Math.max(1, ...(s?.byVendor ?? []).map((v) => v.revenue));
  const smax = Math.max(1, ...(s?.byStatus ?? []).map((v) => v.count));

  return (
    <div className="space-y-6">
      <PageIntro crumb="Admin / Reports" title="Peak hours across the campus." subtitle="Orders by hour (campus time), revenue by vendor and order outcomes." />
      <div className="flex flex-wrap gap-2">
        {(["today", "week", "month"] as const).map((r) => (
          <Button key={r} size="sm" variant={range === r ? "primary" : "outline"} onClick={() => setRange(r)}>
            {r === "today" ? "Today" : r === "week" ? "7 days" : "30 days"}
          </Button>
        ))}
      </div>
      <JoeUsageCard range={range} />
      <Card>
        <p className="mb-6 text-sm text-muted">Orders by hour · {s?.orders.total ?? 0} orders</p>
        <div className="flex h-48 items-end gap-2">
          {hours.map((p) => (
            <div key={p.hour} className="flex h-full flex-1 flex-col items-center justify-end gap-2" title={`${p.value} orders`}>
              <span className="text-[10px] text-muted">{p.value || ""}</span>
              <div className="w-full rounded-t-lg bg-brand/80" style={{ height: `${Math.max(2, (p.value / max) * 100)}%` }} />
              <span className="text-[10px] text-muted">{p.hour}</span>
            </div>
          ))}
        </div>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="font-bold">Revenue by vendor</h2>
          <div className="mt-4 space-y-3">
            {(s?.byVendor ?? []).map((v) => (
              <div key={v.name}>
                <div className="flex justify-between text-sm">
                  <span>{v.name}</span>
                  <span className="text-muted">
                    {formatRs(v.revenue)} · {v.orders} orders
                  </span>
                </div>
                <div className="mt-1 h-2 overflow-hidden rounded-full bg-border">
                  <div className="h-full bg-brand" style={{ width: `${(v.revenue / vmax) * 100}%` }} />
                </div>
              </div>
            ))}
          </div>
        </Card>
        <Card>
          <h2 className="font-bold">Orders by status</h2>
          <div className="mt-4 space-y-3">
            {(s?.byStatus ?? []).map((v) => (
              <div key={v.status}>
                <div className="flex justify-between text-sm">
                  <span>{statusLabel(v.status)}</span>
                  <span className="text-muted">{v.count}</span>
                </div>
                <div className="mt-1 h-2 overflow-hidden rounded-full bg-border">
                  <div className={`h-full ${v.status === "cancelled" ? "bg-danger" : "bg-brand"}`} style={{ width: `${(v.count / smax) * 100}%` }} />
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
      {a && (
        <>
          <div className="grid gap-4 md:grid-cols-4">
            <StatCard icon={ShoppingBag} tone="brand" label="Order value" value={formatRs(a.totals.revenue)} hint={`${a.totals.orders} orders · ${a.totals.delivered} delivered`} />
            <StatCard icon={Percent} tone="info" label="Commission charged" value={formatRs(a.totals.commission)} hint={`Food sales ${formatRs(a.totals.foodSales)}`} />
            <StatCard icon={Receipt} label="Average order" value={formatRs(a.totals.averageOrder)} hint={`Discounts ${formatRs(a.totals.discounts)}`} />
            <StatCard icon={CircleX} tone="danger" label="Cancelled" value={pct(a.totals.cancellationRate)} hint={`${a.totals.cancelled} orders`} />
          </div>
          {a.riders && a.finance && a.retention && (
            <div className="grid gap-4 md:grid-cols-4">
              <StatCard
                icon={Users}
                label="Repeat customers"
                value={pct(a.retention.repeatRate)}
                hint={`${a.retention.repeatCustomers} of ${a.retention.customers}${a.compare?.change.orders != null ? ` · orders ${a.compare.change.orders >= 0 ? "+" : ""}${pct(a.compare.change.orders)} vs before` : ""}`}
              />
              <StatCard icon={Bike} tone="info" label="Riders available now" value={String(a.riders.availableNow)} hint={`${a.riders.onlineNow} online · pickup ${mins(a.riders.avgPickupMinutes)}`} />
              <StatCard icon={RotateCcw} tone="danger" label="Refunds" value={formatRs(a.finance.refundsCompleted)} hint={`${a.finance.pendingRefunds.count} pending · ${formatRs(a.finance.pendingRefunds.amount)}`} />
              <StatCard icon={Store} label="Owed to cafeterias" value={formatRs(a.finance.owedToCafeterias)} hint={`They owe ${formatRs(a.finance.owedByCafeterias)}`} />
            </div>
          )}
          <Card>
            <p className="mb-6 text-sm text-muted">Revenue by day · {trend.length} days</p>
            <div className="flex h-40 items-end gap-1">
              {trend.map((d) => (
                <div key={d.date} className="flex h-full flex-1 flex-col items-center justify-end gap-1" title={`${d.date}: ${formatRs(d.revenue)} · ${d.orders} orders`}>
                  <div className="w-full rounded-t-lg bg-brand/80" style={{ height: `${Math.max(2, (d.revenue / tmax) * 100)}%` }} />
                  {trend.length <= 10 && <span className="text-[10px] text-muted">{d.date.slice(5)}</span>}
                </div>
              ))}
            </div>
          </Card>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <h2 className="font-bold">Top items</h2>
              <div className="mt-4 space-y-3">
                {a.topItems.length === 0 && <p className="text-sm text-muted">No sales in this period yet.</p>}
                {a.topItems.map((i) => (
                  <div key={i.itemId}>
                    <div className="flex justify-between gap-2 text-sm">
                      <span>
                        {i.name} <span className="text-muted">· {i.vendorName}</span>
                      </span>
                      <span className="text-muted">
                        {i.qty} sold · {formatRs(i.revenue)}
                      </span>
                    </div>
                    <div className="mt-1 h-2 overflow-hidden rounded-full bg-border">
                      <div className="h-full bg-brand" style={{ width: `${(i.qty / imax) * 100}%` }} />
                    </div>
                  </div>
                ))}
              </div>
              {a.topCategories.length > 0 && (
                <p className="mt-4 text-sm text-muted">
                  Categories: {a.topCategories.map((c) => `${c.category} ${formatRs(c.revenue)}`).join(" · ")}
                </p>
              )}
            </Card>
            <Card>
              <h2 className="font-bold">Times and customers</h2>
              <ul className="mt-4 space-y-2 text-sm">
                <li className="flex justify-between"><span>Placed to accepted</span><span className="text-muted">{mins(a.kitchen.avgAcceptMinutes)}</span></li>
                <li className="flex justify-between"><span>Prep (accepted to ready)</span><span className="text-muted">{mins(a.kitchen.avgPrepMinutes)} · {pct(a.kitchen.withinQuotedRate)} within the menu estimate</span></li>
                <li className="flex justify-between"><span>Rider accept to delivered</span><span className="text-muted">{mins(a.delivery.avgDeliveryMinutes)} · {pct(a.delivery.onTimeRate)} on time</span></li>
                <li className="flex justify-between"><span>Placed to delivered</span><span className="text-muted">{mins(a.kitchen.avgPlacedToDeliveredMinutes)}</span></li>
                <li className="flex justify-between"><span>Customers who ordered</span><span className="text-muted">{a.customers.active} · {a.customers.new} new · {a.customers.returning} returning</span></li>
              </ul>
              <h3 className="mt-5 text-sm font-bold">Cancellation reasons</h3>
              <ul className="mt-2 space-y-1 text-sm">
                {a.cancellations.reasons.length === 0 && <li className="text-muted">No cancellations.</li>}
                {a.cancellations.reasons.map((r) => (
                  <li key={r.reason} className="flex justify-between gap-2"><span>{r.reason}</span><span className="text-muted">{r.count}</span></li>
                ))}
              </ul>
              {a.cancellations.byWho.length > 0 && (
                <p className="mt-2 text-xs text-muted">By {a.cancellations.byWho.map((w) => `${w.role} ${w.count}`).join(" · ")}</p>
              )}
            </Card>
          </div>
          <Card>
            <h2 className="font-bold">Ratings by cafeteria</h2>
            <div className="overflow-x-auto">
              <table className="mt-3 w-full min-w-[480px] text-left text-sm">
                <thead className="text-muted">
                  <tr>
                    <th className="py-2 font-medium">Cafeteria</th>
                    <th className="font-medium">Orders</th>
                    <th className="font-medium">Food</th>
                    <th className="font-medium">Cleanliness</th>
                    <th className="font-medium">Delivery</th>
                  </tr>
                </thead>
                <tbody>
                  {a.ratingsByVendor.map((v) => (
                    <tr key={v.vendorId} className="border-t border-border">
                      <td className="py-2">{v.name}</td>
                      <td>{v.orders}</td>
                      <td>{v.foodRating ? `${v.foodRating}★ (${v.foodCount})` : "—"}</td>
                      <td>{v.cleanlinessRating ? `${v.cleanlinessRating}★ (${v.cleanlinessCount})` : "—"}</td>
                      <td>{v.deliveryRating ? `${v.deliveryRating}★ (${v.deliveryCount})` : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}
      {riders && (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-bold">Rider performance</h2>
            <select className="field h-9 max-w-52" value={sort} onChange={(e) => setSort(e.target.value as LeaderboardSort)} aria-label="Sort riders">
              <option value="deliveries">Most deliveries</option>
              <option value="onTime">On-time rate</option>
              <option value="speed">Fastest</option>
              <option value="rating">Rating</option>
              <option value="acceptance">Acceptance rate</option>
              <option value="earnings">Earnings</option>
            </select>
          </div>
          <div className="overflow-x-auto">
            <table className="mt-3 w-full min-w-[560px] text-left text-sm">
              <thead className="text-muted">
                <tr>
                  <th className="py-2 font-medium">#</th>
                  <th className="font-medium">Rider</th>
                  <th className="font-medium">Deliveries</th>
                  <th className="font-medium">Avg time</th>
                  <th className="font-medium">On time</th>
                  <th className="font-medium">Accepts</th>
                  <th className="font-medium">Rating</th>
                </tr>
              </thead>
              <tbody>
                {riders.map((r) => (
                  <tr key={r.courierId} className="border-t border-border">
                    <td className="py-2">{r.rank}</td>
                    <td>
                      {r.name} {r.status === "suspended" && <span className="text-xs text-danger">suspended</span>}
                    </td>
                    <td>{r.deliveries}</td>
                    <td>{mins(r.avgDeliveryMinutes)}</td>
                    <td>{pct(r.onTimeRate)}</td>
                    <td>{pct(r.acceptanceRate)}</td>
                    <td>{r.deliveryRating ? `${r.deliveryRating}★ (${r.deliveryRatingCount})` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-muted">On time means delivered within {riders[0]?.targetMinutes ?? 30} minutes of accepting the job.</p>
        </Card>
      )}
      {a && (
        <Card>
          <h2 className="font-bold">Download CSV</h2>
          <div className="mt-3 flex flex-wrap gap-2">
            {(
              [
                ["trend", "Daily trend"],
                ["orders", "Orders"],
                ["ledger", "Ledger"],
                ["payouts", "Rider payouts"],
                ["riders", "Rider performance"],
                ["users", "All users"],
                ["summary", "Summary vs previous period"],
              ] as [CsvExport, string][]
            ).map(([kind, label]) => (
              <Button
                key={kind}
                size="sm"
                variant="outline"
                disabled={exporter.busy === kind}
                onClick={() => void exporter.run(kind, () => downloadCsv(kind, range), (name) => `Downloaded ${name}.`)}
              >
                {label}
              </Button>
            ))}
          </div>
          {exporter.message && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{exporter.message}</p>}
          {exporter.error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{exporter.error}</p>}
        </Card>
      )}
    </div>
  );
}
