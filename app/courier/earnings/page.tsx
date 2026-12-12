"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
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
        <StatCard label="Today" value={formatRs(stats?.today ?? 0)} hint={`${stats?.todayCount ?? 0} completed deliveries`} />
        <StatCard label="This week" value={formatRs(stats?.week ?? 0)} hint={`${stats?.weekCount ?? 0} completed deliveries`} />
        <StatCard
          label="Available to withdraw"
          value={formatRs(available)}
          hint={pending ? `${formatRs(pending)} waiting for approval` : anyLive() ? "Paid to your bank after admin approval" : "Simulated payout in the demo"}
        />
      </div>
      {perf && (
        <Card>
          <h2 className="font-bold">Your performance · last 30 days</h2>
          <div className="mt-3 grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-5">
            <p>
              <span className="block text-muted">Deliveries</span>
              <span className="text-lg font-semibold">{perf.deliveries}</span>
            </p>
            <p>
              <span className="block text-muted">Accept to delivered</span>
              <span className="text-lg font-semibold">{mins(perf.avgDeliveryMinutes)}</span>
            </p>
            <p>
              <span className="block text-muted">On time ({perf.targetMinutes} min)</span>
              <span className="text-lg font-semibold">{pct(perf.onTimeRate)}</span>
            </p>
            <p>
              <span className="block text-muted">Jobs accepted</span>
              <span className="text-lg font-semibold">{pct(perf.acceptanceRate)}</span>
              <span className="block text-xs text-muted">
                {perf.accepted} accepted · {perf.declined} declined{perf.released ? ` · ${perf.released} released` : ""}
              </span>
            </p>
            <p>
              <span className="block text-muted">Delivery rating</span>
              <span className="text-lg font-semibold">{perf.deliveryRating ? `${perf.deliveryRating} / 5` : "—"}</span>
              <span className="block text-xs text-muted">{perf.deliveryRatingCount} ratings</span>
            </p>
          </div>
        </Card>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button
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
        {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
        {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
      </div>
      {cashJobs.length > 0 && (
        <Card className="text-sm">
          <p className="font-semibold">
            {formatRs(cashTotal)} collected in cash · {cashJobs.length} recent deliver{cashJobs.length > 1 ? "ies" : "y"}
          </p>
          <p className="mt-1 text-muted">
            Customers pay these delivery fees to you in cash at the handover, so they count in your earnings above but are not in your J Eats wallet and
            can&apos;t be withdrawn here. If a customer didn&apos;t pay, report it from Delivery Jobs → Completed within 24 hours.
          </p>
        </Card>
      )}
      {txns.length === 0 && (
        <Card className="text-sm text-muted">
          {cashJobs.length ? "No payments into your J Eats wallet yet." : "No earnings yet. Complete a delivery to get paid."}
        </Card>
      )}
      {txns.map((t) => (
        <Card key={t.id} className="flex flex-wrap justify-between gap-2 py-3">
          <span>
            {t.label} <span className="text-xs text-muted">· {formatWhen(t.createdAt, t.at)}</span>
          </span>
          <span className={`font-semibold ${t.type === "credit" ? "text-brand" : "text-muted"}`}>
            {t.type === "credit" ? "+" : "−"}
            {formatRs(t.amount)}
          </span>
        </Card>
      ))}
    </div>
  );
}
