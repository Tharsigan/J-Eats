"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Button } from "@/components/ui/Button";
import { EmptyState, Panel } from "@/components/ui/Panel";
import { ArrowDownLeft, ArrowUpRight, Banknote, CalendarDays, Gauge, Landmark, Receipt, Sun } from "lucide-react";
import { StatCard } from "@/components/ui/StatCard";
import { getCourierPerformance, mins, pct } from "@/lib/api/analytics";
import { anyLive } from "@/lib/api/client";
import { getRiderStats, withdrawEarnings } from "@/lib/api/courier";
import { getWallet } from "@/lib/api/wallet";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { formatRs, formatWhen } from "@/lib/utils";

export default function EarningsPage() {
  const { data: stats } = useApi(getRiderStats);
  const { data: wallet } = useApi(getWallet);
  const { data: perf } = useApi(() => getCourierPerformance("month"), []);
  const { busy, error, message, run } = useAction();
  const txns = wallet?.txns ?? [];
  const pending = stats?.pendingPayout ?? 0;
  const available = Math.max(0, (wallet?.balance ?? 0) - pending);
  // Fees customers paid in cash go straight to the rider, so they never reach the J Eats wallet.
  const cashJobs = (stats?.history ?? []).filter((j) => j.status === "delivered" && j.cashFee);
  const cashTotal = cashJobs.reduce((n, j) => n + (j.payout ?? 0), 0);

  return (
    <div className="space-y-6">
      <PageIntro crumb="Rider / Earnings & Wallet" title="Your campus runs, paid." subtitle={anyLive() ? "Rider wallet. A withdrawal is paid to your bank once the J Eats admin approves it." : "Rider wallet. Withdrawals are simulated bank transfers."} />
      <div className="grid gap-4 md:grid-cols-3">
        <StatCard icon={Sun} tone="brand" label="Today" value={formatRs(stats?.today ?? 0)} hint={`${stats?.todayCount ?? 0} completed deliveries`} />
        <StatCard icon={CalendarDays} tone="info" label="This week" value={formatRs(stats?.week ?? 0)} hint={`${stats?.weekCount ?? 0} completed deliveries`} />
        <StatCard
          icon={Landmark}
          tone="navy"
          label="Available to withdraw"
          value={formatRs(available)}
          hint={pending ? `${formatRs(pending)} waiting for approval` : anyLive() ? "Paid to your bank after admin approval" : "Simulated payout in the demo"}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="min-w-0 space-y-6">
          {perf && (
            <Panel title="Your performance" description="Last 30 days" icon={Gauge}>
              <dl className="grid gap-x-6 gap-y-5 text-sm sm:grid-cols-2 lg:grid-cols-5">
                <div>
                  <dt className="text-xs font-medium text-muted">Deliveries</dt>
                  <dd className="num mt-1 font-display text-xl font-bold">{perf.deliveries}</dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-muted">Accept to delivered</dt>
                  <dd className="num mt-1 font-display text-xl font-bold">{mins(perf.avgDeliveryMinutes)}</dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-muted">On time ({perf.targetMinutes} min)</dt>
                  <dd className="num mt-1 font-display text-xl font-bold">{pct(perf.onTimeRate)}</dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-muted">Jobs accepted</dt>
                  <dd className="num mt-1 font-display text-xl font-bold">{pct(perf.acceptanceRate)}</dd>
                  <dd className="mt-0.5 text-xs text-muted">
                    {perf.accepted} accepted · {perf.declined} declined{perf.released ? ` · ${perf.released} released` : ""}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs font-medium text-muted">Delivery rating</dt>
                  <dd className="num mt-1 font-display text-xl font-bold">{perf.deliveryRating ? `${perf.deliveryRating} / 5` : "—"}</dd>
                  <dd className="mt-0.5 text-xs text-muted">{perf.deliveryRatingCount} ratings</dd>
                </div>
              </dl>
            </Panel>
          )}

          <Panel title="Wallet activity" description="Payments into and out of your J Eats wallet" icon={Receipt} flush>
            {txns.length === 0 ? (
              <EmptyState icon={Receipt} title={cashJobs.length ? "No wallet payments yet" : "No earnings yet"}>
                {cashJobs.length ? "No payments into your J Eats wallet yet." : "No earnings yet. Complete a delivery to get paid."}
              </EmptyState>
            ) : (
              <ul className="divide-y divide-border">
                {txns.map((t) => (
                  <li key={t.id} className="flex items-center gap-3 px-5 py-3.5">
                    <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-full ${t.type === "credit" ? "bg-brand-soft text-brand" : "bg-surface-2 text-muted"}`}>
                      {t.type === "credit" ? <ArrowDownLeft aria-hidden className="h-4 w-4" /> : <ArrowUpRight aria-hidden className="h-4 w-4" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-semibold">{t.label}</span>
                      <span className="block text-xs text-muted">{formatWhen(t.createdAt, t.at)}</span>
                    </span>
                    <span className={`num text-sm font-bold ${t.type === "credit" ? "text-brand" : "text-muted"}`}>
                      {t.type === "credit" ? "+" : "−"}
                      {formatRs(t.amount)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>

        <div className="min-w-0 space-y-6">
          <Panel title="Withdraw" icon={Landmark}>
            <p className="text-sm text-muted">Available now</p>
            <p className="num mt-1 font-display text-3xl font-extrabold text-navy dark:text-text">{formatRs(available)}</p>
            {pending > 0 && <p className="mt-1 text-xs text-warn">{formatRs(pending)} waiting for approval</p>}
            <Button
              className="mt-4 w-full"
              disabled={busy === "w" || !available || pending > 0}
              onClick={() =>
                void run("w", withdrawEarnings, (r) =>
                  r.status === "pending"
                    ? `Payout request for ${formatRs(r.amount)} sent. J Eats will transfer it once an admin approves.`
                    : `${formatRs(r.amount)} sent to your bank account (simulated).`,
                )
              }
            >
              Withdraw {formatRs(available)}
            </Button>
            {message && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{message}</p>}
            {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
          </Panel>
          {cashJobs.length > 0 && (
            <Panel title="Cash fees" icon={Banknote}>
              <p className="num font-display text-2xl font-extrabold">{formatRs(cashTotal)}</p>
              <p className="text-xs text-muted">
                collected in cash · {cashJobs.length} recent deliver{cashJobs.length > 1 ? "ies" : "y"}
              </p>
              <p className="mt-3 text-sm text-muted">
                Customers pay these delivery fees to you in cash at the handover, so they count in your earnings above but are not in your J Eats wallet and
                can&apos;t be withdrawn here. If a customer didn&apos;t pay, report it from Delivery Jobs → Completed within 24 hours.
              </p>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
