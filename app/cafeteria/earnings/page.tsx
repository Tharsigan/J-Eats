"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Card } from "@/components/ui/Card";
import { EmptyState, Panel } from "@/components/ui/Panel";
import { HandCoins, Landmark, Percent, Receipt, TrendingUp } from "lucide-react";
import { StatCard } from "@/components/ui/StatCard";
import { getCafeteriaFinance } from "@/lib/api/finance";
import { useApi } from "@/lib/hooks/useApi";
import { formatRs, formatWhen } from "@/lib/utils";

export default function CafeteriaEarningsPage() {
  const { data: f, error, loading } = useApi(getCafeteriaFinance);

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Cafeteria / Earnings"
        title="What you've earned, and what you're owed."
        subtitle={`${f?.vendorName ?? "Your cafeteria"} · ${
          f && f.commissionEnabled ? `J Eats keeps ${f.commissionRate}% commission on each order and pays out the rest.` : "J Eats charges no commission: you are paid the full food price of every order."
        }`}
      />
      {error && <Card className="note-danger text-sm">{error}</Card>}
      {loading && !f && !error && <Card className="text-sm text-muted">Loading earnings…</Card>}
      {f && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              icon={Landmark}
              tone="navy"
              label="J Eats owes you"
              value={formatRs(Math.max(0, f.balance))}
              hint={f.balance < 0 ? `You owe J Eats ${formatRs(-f.balance)} from earlier cash sales` : "Paid to you by the J Eats admin"}
            />
            <StatCard icon={TrendingUp} tone="brand" label="Earned from orders" value={formatRs(f.earned)} hint={`${f.deliveredOrders} completed order${f.deliveredOrders === 1 ? "" : "s"}`} />
            <StatCard
              icon={Percent}
              tone="info"
              label="Commission"
              value={formatRs(f.commission)}
              hint={f.commissionEnabled ? `${f.commissionRate}% of each order` : "None on new orders · older orders keep the rate they were placed with"}
            />
            <StatCard icon={HandCoins} label="Paid out to you" value={formatRs(f.settled)} hint={f.cashCollected ? `Cash you collected ${formatRs(f.cashCollected)}` : undefined} />
          </div>
          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <Panel title="Recent money movements" icon={Receipt} flush>
            <table className="table-flush w-full min-w-[560px] text-left text-sm">
              <thead>
                <tr>
                  <th>When</th>
                  <th>What</th>
                  <th className="text-right">Amount</th>
                  <th className="text-right">Balance</th>
                </tr>
              </thead>
              <tbody>
                {f.transactions.length === 0 && (
                  <tr>
                    <td colSpan={4} className="text-muted">
                      Nothing yet. Earnings appear when an order is completed.
                    </td>
                  </tr>
                )}
                {f.transactions.map((t) => (
                  <tr key={t.id}>
                    <td className="text-muted">{formatWhen(t.createdAt)}</td>
                    <td className="font-medium">{t.label ?? t.kind.replaceAll("_", " ")}</td>
                    <td className={`num text-right font-semibold ${t.direction === "debit" ? "text-danger" : "text-brand"}`}>
                      {t.direction === "debit" ? "−" : "+"}
                      {formatRs(t.amount)}
                    </td>
                    <td className="num text-right">{t.balanceAfter === null ? "—" : formatRs(t.balanceAfter)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
          <Panel title="Payments from J Eats" icon={Landmark} flush>
            {f.settlements.length === 0 ? (
              <EmptyState icon={Landmark} title="No payments yet" className="py-6" />
            ) : (
              <ul className="divide-y divide-border">
                {f.settlements.map((s) => (
                  <li key={s.id} className="px-5 py-3 text-sm">
                    <p className="flex items-baseline justify-between gap-2">
                      <span className="num font-display font-bold">{formatRs(s.amount)}</span>
                      <span className="text-xs text-muted">{formatWhen(s.createdAt)}</span>
                    </p>
                    <p className="text-xs text-muted">
                      {s.method}
                      {s.reference && ` · ref ${s.reference}`}
                      {s.note && ` · ${s.note}`}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          </div>
        </>
      )}
    </div>
  );
}
