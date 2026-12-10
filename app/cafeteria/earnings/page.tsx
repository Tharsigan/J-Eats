"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Card } from "@/components/ui/Card";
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
              label="J Eats owes you"
              value={formatRs(Math.max(0, f.balance))}
              hint={f.balance < 0 ? `You owe J Eats ${formatRs(-f.balance)} from earlier cash sales` : "Paid to you by the J Eats admin"}
            />
            <StatCard label="Earned from orders" value={formatRs(f.earned)} hint={`${f.deliveredOrders} completed order${f.deliveredOrders === 1 ? "" : "s"}`} />
            <StatCard
              label="Commission"
              value={formatRs(f.commission)}
              hint={f.commissionEnabled ? `${f.commissionRate}% of each order` : "None on new orders · older orders keep the rate they were placed with"}
            />
            <StatCard label="Paid out to you" value={formatRs(f.settled)} hint={f.cashCollected ? `Cash you collected ${formatRs(f.cashCollected)}` : undefined} />
          </div>
          <Card>
            <h2 className="font-bold">Payments from J Eats</h2>
            {f.settlements.length === 0 && <p className="mt-2 text-sm text-muted">No payments yet.</p>}
            <div className="mt-2 space-y-1 text-sm">
              {f.settlements.map((s) => (
                <p key={s.id} className="flex flex-wrap justify-between gap-2">
                  <span>
                    {formatRs(s.amount)} · {s.method}
                    {s.reference && ` · ref ${s.reference}`}
                    {s.note && ` · ${s.note}`}
                  </span>
                  <span className="text-muted">{formatWhen(s.createdAt)}</span>
                </p>
              ))}
            </div>
          </Card>
          <Card className="overflow-x-auto p-0">
            <h2 className="px-4 pt-4 font-bold">Recent money movements</h2>
            <table className="mt-3 w-full text-left text-sm">
              <thead className="bg-bg text-muted">
                <tr>
                  <th className="px-4 py-3 font-medium">When</th>
                  <th className="font-medium">What</th>
                  <th className="text-right font-medium">Amount</th>
                  <th className="pr-4 text-right font-medium">Balance</th>
                </tr>
              </thead>
              <tbody>
                {f.transactions.length === 0 && (
                  <tr>
                    <td colSpan={4} className="px-4 py-3 text-muted">
                      Nothing yet. Earnings appear when an order is completed.
                    </td>
                  </tr>
                )}
                {f.transactions.map((t) => (
                  <tr key={t.id} className="border-t border-border">
                    <td className="px-4 py-3 text-muted">{formatWhen(t.createdAt)}</td>
                    <td>{t.label ?? t.kind.replaceAll("_", " ")}</td>
                    <td className={`text-right ${t.direction === "debit" ? "text-danger" : ""}`}>
                      {t.direction === "debit" ? "−" : "+"}
                      {formatRs(t.amount)}
                    </td>
                    <td className="pr-4 text-right">{t.balanceAfter === null ? "—" : formatRs(t.balanceAfter)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </>
      )}
    </div>
  );
}
