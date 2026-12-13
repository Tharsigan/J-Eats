"use client";

import { Badge, type BadgeTone } from "@/components/ui/Badge";
import type { ActiveDelivery, RiderDeliveries, RouteStop } from "@/lib/api/courier";
import { cn, formatRs } from "@/lib/utils";
import { Clock, Layers, MapPin, Store } from "lucide-react";
import Link from "next/link";

/** "12:40" in the campus's local time. */
export function clockTime(iso?: string | null) {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

/** Where one delivery is in its own lifecycle, in the rider's words. */
export function deliveryStage(d: ActiveDelivery): { label: string; tone: BadgeTone } {
  if (d.status === "picked") return { label: "On the way", tone: "info" };
  if (d.order?.status === "ready") return { label: "Ready for pickup", tone: "brand" };
  return { label: "Pickup pending", tone: "warn" };
}

/** Active deliveries 4/10 with each order, grouped by batch (the same or nearby canteens). */
export function ActiveDeliveries({ data, compact = false }: { data: RiderDeliveries; compact?: boolean }) {
  const byBatch = data.batches.map((b) => ({ ...b, items: data.deliveries.filter((d) => d.batchId === b.id) }));
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2 text-sm">
        <span className="font-semibold">
          Active deliveries <span className="num">{data.active}/{data.capacity}</span>
        </span>
        <span className="text-xs text-muted">
          {data.remaining > 0 ? `${data.remaining} more can be added` : "Full: finish one to take another"}
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-surface-2" aria-hidden>
        <div className="h-full rounded-full bg-brand transition-[width]" style={{ width: `${(data.active / Math.max(1, data.capacity)) * 100}%` }} />
      </div>
      {byBatch.map((b) => (
        <div key={b.id} className="rounded-xl border border-border">
          <p className="flex items-center gap-1.5 border-b border-border px-3 py-2 text-xs font-semibold text-muted">
            {b.items.length > 1 ? <Layers aria-hidden className="h-3.5 w-3.5 text-brand" /> : <Store aria-hidden className="h-3.5 w-3.5 text-brand" />}
            {b.items.length > 1 ? `Batch · ${b.items.length} orders · ` : ""}
            {b.pickups.join(" + ")}
          </p>
          <ul className="divide-y divide-border">
            {b.items.slice(0, compact ? 4 : undefined).map((d) => {
              const st = deliveryStage(d);
              return (
                <li key={d.id}>
                  <Link href={`/courier/navigate?job=${encodeURIComponent(d.id)}`} className="flex items-center gap-3 px-3 py-2.5 text-sm hover:bg-surface-2/60">
                    <span className="min-w-0 flex-1">
                      <span className="block font-semibold">
                        {d.stopSeq ? <span className="num mr-1.5 text-xs text-muted">#{d.stopSeq}</span> : null}
                        {d.orderId}
                      </span>
                      <span className="block truncate text-xs text-muted">
                        <MapPin aria-hidden className="mr-0.5 inline h-3 w-3" />
                        {d.to}
                        {d.dropoffEta ? ` · ETA ${clockTime(d.dropoffEta)}` : ""}
                      </span>
                    </span>
                    {d.late && <Badge tone="danger">Running late</Badge>}
                    <Badge tone={st.tone} dot>{st.label}</Badge>
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );
}

/** The recommended order of stops, with times. Pickups collect every order of that counter. */
export function RoutePlan({ data, selected }: { data: RiderDeliveries; selected?: string }) {
  if (!data.route.length) return null;
  const firstOpen = data.route[0]?.key;
  return (
    <ol className="relative space-y-2 text-sm">
      {data.route.map((s: RouteStop) => {
        const pickup = s.kind === "pickup";
        const mine = !pickup && s.jobId === selected;
        const notReady = pickup && s.readyAt && s.arriveAt && new Date(s.readyAt) > new Date(s.arriveAt);
        return (
          <li
            key={s.key}
            className={cn(
              "flex items-start gap-3 rounded-xl border p-3",
              s.key === firstOpen ? "border-brand/40 bg-brand-soft/60" : mine ? "border-blue/40" : "border-border bg-surface",
            )}
          >
            <span
              className={cn(
                "grid h-7 w-7 shrink-0 place-items-center rounded-full text-xs font-bold",
                pickup ? "bg-navy text-on-navy" : "bg-blue/15 text-blue",
              )}
            >
              {s.seq}
            </span>
            <span className="min-w-0 flex-1">
              <span className="flex flex-wrap items-center gap-x-2 font-semibold">
                {pickup ? <Store aria-hidden className="h-4 w-4 text-brand" /> : <MapPin aria-hidden className="h-4 w-4 text-blue" />}
                {pickup ? `Collect at ${s.name}` : `Deliver ${s.orderId} · ${s.name}`}
              </span>
              <span className="block text-xs text-muted">
                {pickup ? `${s.orderIds?.length ?? 0} order${(s.orderIds?.length ?? 0) === 1 ? "" : "s"}: ${(s.orderIds ?? []).join(", ")}` : ""}
                {s.arriveAt ? `${pickup ? " · " : ""}arrive ~${clockTime(s.arriveAt)}` : ""}
                {notReady ? ` · food ready ~${clockTime(s.readyAt)}` : ""}
                {!pickup && s.dueAt ? ` · due ${clockTime(s.dueAt)}` : ""}
              </span>
            </span>
            {s.late ? <Badge tone="danger">Late</Badge> : s.key === firstOpen ? <Badge tone="brand" dot>Next</Badge> : null}
          </li>
        );
      })}
      <li className="flex items-center gap-1.5 px-1 text-xs text-muted">
        <Clock aria-hidden className="h-3.5 w-3.5" />
        {data.routeApproximate ? "Times are estimates from straight-line distance and kitchen times." : ""}
        {data.routeChanged ? " The order of stops changed because a quicker route was found." : ""}
      </li>
    </ol>
  );
}

/** One line per delivery for the earnings note: each order is paid on its own. */
export function batchPayoutText(data: RiderDeliveries) {
  const sum = data.deliveries.reduce((n, d) => n + d.payout, 0);
  return `${data.deliveries.length} deliver${data.deliveries.length === 1 ? "y" : "ies"} · ${formatRs(sum)} in fees, each paid on its own delivery`;
}
