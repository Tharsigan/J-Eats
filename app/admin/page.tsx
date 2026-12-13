"use client";

import { OrderStatusBadge } from "@/components/orders/OrderStatusBadge";
import { DashboardHero, HeroToggle } from "@/components/ui/DashboardHero";
import { Panel } from "@/components/ui/Panel";
import { Activity, ArrowRight, Banknote, BarChart3, Bike, ClipboardCheck, ScrollText, ShieldCheck, ShoppingBag, Store, Users } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { buttonClass } from "@/components/ui/Button";
import { StatCard } from "@/components/ui/StatCard";
import { anyLive, paymentMode } from "@/lib/api/client";
import { awaitingEmail, canApprove } from "@/lib/admin/categories";
import { getDispatch, getLogs, getPlatformStats, getSettings, listAllOrders, listPendingApprovals } from "@/lib/api/admin";
import { simulatedGps } from "@/lib/api/tracking";
import type { StatsRange } from "@/lib/api/cafeteria";
import { useApi } from "@/lib/hooks/useApi";
import { formatRs, formatWhen, timeAgo } from "@/lib/utils";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CancelOrderDialog } from "@/components/orders/CancelOrderDialog";
import { AssignRiderDialog } from "@/components/orders/AssignRiderDialog";
import { canCancel } from "@/lib/cancel";
import type { Order } from "@/lib/types";

const RANGES: { id: StatsRange; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "week", label: "7 days" },
  { id: "month", label: "30 days" },
];

const pct = (n: number, total: number) => (total ? `${((n / total) * 100).toFixed(1)}%` : "0%");

export default function AdminHome() {
  const [range, setRange] = useState<StatsRange>("today");
  const { data: s } = useApi(() => getPlatformStats(range), [range]);
  const { data: logs } = useApi(getLogs);
  const { data: orders, reload: reloadOrders } = useApi(listAllOrders);
  const [cancelling, setCancelling] = useState<Order | null>(null);
  const [assigning, setAssigning] = useState<Order | null>(null);
  const [cancelledMsg, setCancelledMsg] = useState("");
  const { data: settings } = useApi(getSettings);
  const { data: dispatch } = useApi(getDispatch, [], 15_000);
  const offerFor = (jobId?: string) => dispatch?.jobs.find((j) => j.id === jobId && j.status === "open" && j.offeredTo);
  // Pending counts come from the same list the Pending Approvals page shows, so the two always agree.
  const { data: applications } = useApi(listPendingApprovals);
  const ready = (applications ?? []).filter(canApprove);
  const waiting = (applications ?? []).filter(awaitingEmail).length;
  const readyBy = (role: string) => ready.filter((a) => a.role === role).length;
  const router = useRouter();

  // Older notifications link to /admin#pending-approvals: send them to the page.
  useEffect(() => {
    if (window.location.hash === "#pending-approvals") router.replace("/admin/approvals");
  }, [router]);
  const max = Math.max(1, ...(s?.byHour ?? []).map((p) => p.value));
  const label = RANGES.find((r) => r.id === range)!.label;
  const live = (orders ?? []).filter((o) => ["placed", "accepted", "preparing", "ready", "out_for_delivery"].includes(o.status));

  const mode = paymentMode(settings);
  const statusRows: { label: string; value: string; tone: "ok" | "warn" | "danger" | "off"; note?: string }[] = [
    { label: "Ordering", value: settings?.orderingOpen === false ? "Paused" : "Open", tone: settings?.orderingOpen === false ? "danger" : "ok" },
    {
      label: "Rider fees",
      value: `${settings?.weatherMode === "rainy" ? "Rainy" : "Normal"} rates`,
      tone: settings?.weatherMode === "rainy" ? "warn" : "ok",
      note: `Paid in cash · J Eats takes nothing · cash until ${settings?.cashCutoffHour ?? 11}:00`,
    },
    mode === "payhere"
      ? { label: "Payments", value: "PayHere", tone: "ok" }
      : mode === "unavailable"
        ? { label: "Online payments", value: "Off", tone: "off", note: "Customers pay with their wallet or cash. Card payments and online top-ups are switched off." }
        : mode === "demo"
          ? { label: "Payments", value: "Browser demo", tone: "warn" }
          : { label: "Payments", value: "Simulated", tone: "warn", note: "No money is charged yet. Set PAYMENT_GATEWAY=payhere in backend/.env to take real card payments." },
    dispatch?.settings.autoDispatch === false
      ? { label: "Rider assignment", value: "Job board only", tone: "warn", note: "Automatic assignment is off. Turn it on in System Settings." }
      : {
          label: "Rider assignment",
          value: dispatch ? "Automatic" : "…",
          tone: "ok",
          note: `Nearest rider with a fresh location gets each new delivery first, then the job board.${simulatedGps() ? " Riders' positions are simulated in the browser demo." : ""}`,
        },
  ];
  const dot = { ok: "bg-brand", warn: "bg-warn", danger: "bg-danger", off: "bg-subtle" } as const;
  const custRows = [
    ["Student", s?.customers.student ?? 0],
    ["Academic Staff", s?.customers.academic ?? 0],
    ["Non-Academic Staff", s?.customers.nonAcademic ?? 0],
  ] as const;

  return (
    <div>
      <DashboardHero
        eyebrow="Admin overview"
        title="A clear view of campus operations."
        subtitle={`Authorised administrator · ${anyLive() ? "Live platform overview" : "Live demo platform overview"}`}
        actions={<HeroToggle label="Period" value={range} options={RANGES.map((r) => ({ value: r.id, label: r.label }))} onChange={setRange} />}
        stats={[
          { label: `Order volume · ${label}`, value: formatRs(s?.volume ?? 0), hint: mode === "simulated" ? "Simulated receipts" : `${s?.orders.total ?? 0} orders`, icon: Banknote },
          { label: "Live orders", value: String(live.length), hint: `${s?.orders.active ?? 0} active now`, icon: Activity },
          { label: "Active deliveries", value: String(s?.activeDeliveries ?? 0), hint: `${s?.riders.online ?? 0} riders online`, icon: Bike },
          { label: "Pending approvals", value: applications ? String(ready.length) : "…", hint: waiting ? `${waiting} awaiting email` : "Ready to review", icon: ClipboardCheck },
        ]}
      />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          icon={Users}
          tone="brand"
          href="/admin/users?role=customer"
          label="Customers"
          value={String(s?.customers.total ?? 0)}
          hint={`${s?.customers.student ?? 0} students · ${s?.customers.academic ?? 0} academic · ${s?.customers.nonAcademic ?? 0} non-academic`}
        />
        <StatCard icon={Bike} tone="warn" href="/admin/users?role=courier" label="Riders" value={String((s?.riders.approved ?? 0) + (s?.riders.pending ?? 0))} hint={`${s?.riders.approved ?? 0} approved · ${s?.riders.pending ?? 0} pending · ${s?.riders.online ?? 0} online`} />
        <StatCard
          icon={Store}
          tone="info"
          href="/admin/users?role=cafeteria"
          label="Cafeterias"
          value={String((s?.cafeterias.approved ?? 0) + (s?.cafeterias.pending ?? 0))}
          hint={`${s?.cafeterias.approved ?? 0} approved · ${s?.cafeterias.pending ?? 0} pending`}
        />
        <StatCard
          icon={ShoppingBag}
          href="/admin/analytics"
          label={`Orders · ${label}`}
          value={String(s?.orders.total ?? 0)}
          hint={`${s?.orders.completed ?? 0} completed · ${s?.orders.active ?? 0} active now · ${s?.orders.cancelled ?? 0} cancelled`}
        />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="min-w-0 space-y-6">
          <Panel title={`Orders by hour · ${label}`} icon={BarChart3}>
            <div className="flex h-44 items-end gap-1.5 sm:gap-2">
              {(s?.byHour ?? []).map((p) => (
                <div key={p.hour} className="group flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1" title={`${p.value} orders`}>
                  <span className="text-[10px] text-muted opacity-0 transition group-hover:opacity-100">{p.value}</span>
                  <div className="w-full max-w-10 rounded-t-md bg-[linear-gradient(180deg,var(--brand),color-mix(in_srgb,var(--brand)_70%,var(--navy)))]" style={{ height: `${Math.max(2, (p.value / max) * 100)}%` }} />
                  <span className="text-[10px] text-muted">{p.hour}h</span>
                </div>
              ))}
            </div>
          </Panel>
          <Panel title="Live orders" description={`${live.length} in progress`} icon={Activity} flush>
            <table className="table-flush w-full min-w-[640px] text-left text-sm">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Customer</th>
                  <th>Vendor</th>
                  <th className="text-right">Total</th>
                  <th>Status</th>
                  <th className="text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {live.length === 0 && (
                  <tr>
                    <td colSpan={6} className="text-muted">
                      No live orders.
                    </td>
                  </tr>
                )}
                {live.slice(0, 20).map((o) => (
                  <tr key={o.id}>
                    <td className="font-semibold">
                      {o.id} <span className="font-normal text-muted">· {formatWhen(o.createdAt)}</span>
                    </td>
                    <td>{o.customerName}</td>
                    <td>{o.vendorName}</td>
                    <td className="num text-right font-medium">{formatRs(o.total)}</td>
                    <td>
                      <OrderStatusBadge status={o.status} />
                    </td>
                    <td className="space-x-1.5 text-right">
                      {offerFor(o.jobId) && !o.courierId && (
                        <span className="text-xs text-muted">Offered to {offerFor(o.jobId)?.offeredToName ?? "a rider"}</span>
                      )}
                      {o.fulfillment === "delivery" && o.jobId && !o.courierId &&
                        ["accepted", "preparing", "ready"].includes(o.status) && (
                        <button
                          type="button"
                          className="rounded-full border border-brand/40 px-2.5 py-1 text-xs font-semibold text-brand hover:bg-brand-soft"
                          onClick={() => setAssigning(o)}
                        >
                          Assign rider
                        </button>
                      )}
                      {canCancel(o, "admin") && (
                        <button
                          type="button"
                          className="rounded-full border border-danger/40 px-2.5 py-1 text-xs font-semibold text-danger hover:bg-danger-soft"
                          onClick={() => setCancelling(o)}
                        >
                          Cancel
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {cancelledMsg && <p className="note-ok m-4 rounded-xl px-3 py-2 text-sm">{cancelledMsg}</p>}
          </Panel>
          <Panel
            title="Recent activity"
            icon={ScrollText}
            flush
            actions={
              <Link href="/admin/logs" className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand hover:underline">
                Full activity log <ArrowRight aria-hidden className="h-4 w-4" />
              </Link>
            }
          >
            <ul className="divide-y divide-border">
              {(logs ?? []).length === 0 && <li className="px-5 py-4 text-sm text-muted">No activity yet.</li>}
              {(logs ?? []).slice(0, 6).map((l) => (
                <li key={l.id} className="flex items-center gap-3 px-5 py-3 text-sm">
                  <span
                    aria-hidden
                    className={`h-2 w-2 shrink-0 rounded-full ${l.level === "warn" ? "bg-warn" : l.level === "error" ? "bg-danger" : l.level === "ok" ? "bg-brand" : "bg-blue"}`}
                  />
                  <span className="min-w-0 flex-1">{l.msg}</span>
                  <Badge tone={l.level === "warn" ? "warn" : l.level === "error" ? "danger" : l.level === "ok" ? "soft" : "info"} className="uppercase">
                    {l.level}
                  </Badge>
                  <span className="w-20 shrink-0 text-right text-xs text-muted">{timeAgo(l.createdAt ?? l.at)}</span>
                </li>
              ))}
            </ul>
          </Panel>
        </div>

        <div className="min-w-0 space-y-6">
          <Panel title="Approvals" icon={ClipboardCheck}>
            <p className="flex items-baseline gap-2">
              <span className="num font-display text-4xl font-extrabold text-navy dark:text-text">{applications ? ready.length : "…"}</span>
              <span className="text-sm text-muted">ready to review</span>
            </p>
            <ul className="mt-3 grid grid-cols-3 gap-2 text-center">
              {(
                [
                  ["Customers", readyBy("customer")],
                  ["Riders", readyBy("courier")],
                  ["Cafeterias", readyBy("cafeteria")],
                ] as const
              ).map(([k, v]) => (
                <li key={k} className="rounded-xl bg-surface-2 px-2 py-2.5">
                  <span className="num block font-display text-lg font-bold">{v}</span>
                  <span className="block text-[11px] text-muted">{k}</span>
                </li>
              ))}
            </ul>
            {!applications ? (
              <p className="mt-4 text-sm text-muted">Checking applications…</p>
            ) : ready.length > 0 ? (
              <p className="note-warn mt-4 rounded-xl px-3 py-2 text-sm">
                {readyBy("courier")} rider, {readyBy("cafeteria")} cafeteria and {readyBy("customer")} customer applications need review.
                {waiting ? ` ${waiting} more ${waiting === 1 ? "is" : "are"} waiting for the applicant to confirm their email.` : ""}
              </p>
            ) : (
              <p className="note-ok mt-4 rounded-xl px-3 py-2 text-sm">
                All applications are reviewed.{waiting ? ` ${waiting} ${waiting === 1 ? "is" : "are"} waiting for the applicant to confirm their email.` : ""}
              </p>
            )}
            <Link href="/admin/approvals" className={buttonClass({ className: "mt-4 w-full" })}>
              Review pending approvals <ArrowRight aria-hidden className="h-4 w-4" />
            </Link>
          </Panel>
          <Panel title="System status" icon={ShieldCheck}>
            <ul className="-my-1 divide-y divide-border">
              {statusRows.map((r) => (
                <li key={r.label} className="py-3">
                  <p className="flex items-center justify-between gap-3 text-sm">
                    <span className="font-medium">{r.label}</span>
                    <span className="inline-flex items-center gap-1.5 font-semibold">
                      <span aria-hidden className={`h-2 w-2 rounded-full ${dot[r.tone]}`} />
                      {r.value}
                    </span>
                  </p>
                  {r.note && <p className="mt-1 text-xs text-muted">{r.note}</p>}
                </li>
              ))}
            </ul>
            <Link href="/admin/logs" className={buttonClass({ variant: "outline", size: "sm", className: "mt-3" })}>Open System Settings</Link>
          </Panel>
          <Panel title="Customer accounts" description={`${s?.customers.total ?? 0} total customers`} icon={Users}>
            <ul className="space-y-3">
              {custRows.map(([k, v]) => (
                <li key={k}>
                  <p className="flex justify-between text-sm">
                    <span>{k}</span>
                    <span className="num font-semibold">
                      {v} <span className="font-normal text-muted">· {pct(v, s?.customers.total ?? 0)}</span>
                    </span>
                  </p>
                  <span className="mt-1.5 block h-1.5 overflow-hidden rounded-full bg-surface-2">
                    <span className="block h-full rounded-full bg-brand" style={{ width: pct(v, s?.customers.total ?? 0) }} />
                  </span>
                </li>
              ))}
            </ul>
            <Link href="/admin/users" className={buttonClass({ variant: "outline", size: "sm", className: "mt-4" })}>Manage users</Link>
          </Panel>
        </div>
      </div>
      {assigning && (
        <AssignRiderDialog
          order={assigning}
          onClose={() => setAssigning(null)}
          onAssigned={(name) => {
            setCancelledMsg(`${assigning.id} assigned to ${name}. The rider, customer and cafeteria were told.`);
            void reloadOrders();
          }}
        />
      )}
      {cancelling && (
        <CancelOrderDialog
          order={cancelling}
          role="admin"
          onClose={() => setCancelling(null)}
          onCancelled={(o) => {
            setCancelledMsg(`${o.id} cancelled. The customer and the cafeteria were told why.`);
            void reloadOrders();
          }}
        />
      )}
    </div>
  );
}
