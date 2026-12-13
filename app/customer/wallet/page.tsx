"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState, Panel, PillTabs } from "@/components/ui/Panel";
import { Activity, ArrowDownLeft, ArrowUpRight, Download, PlusCircle, Receipt, ShieldCheck, Wallet as WalletIcon } from "lucide-react";
import { PAYMENTS_UNAVAILABLE, paymentMode } from "@/lib/api/client";
import { getPaymentConfig, getWallet, requestTopUp, TOPUP_MAX, TOPUP_MIN } from "@/lib/api/wallet";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { downloadText, formatRs, formatWhen } from "@/lib/utils";
import { useMemo, useState } from "react";

const PRESETS = [500, 1000, 2000];
const TABS = ["All", "Top-ups", "Payments", "Refunds"] as const;

export default function WalletPage() {
  const { data: wallet } = useApi(getWallet);
  const { data: payConfig } = useApi(getPaymentConfig);
  const pay = paymentMode(payConfig);
  const canTopUp = pay !== "unavailable";
  const methods = pay === "payhere" ? ["Card or eZ Cash (PayHere)"] : ["Card (simulated)", "Dialog eZ Cash (simulated)", "Bank transfer (simulated)"];
  const [amount, setAmount] = useState(1000);
  const [methodPick, setMethod] = useState("Card (simulated)");
  const method = methods.includes(methodPick) ? methodPick : methods[0];
  const [tab, setTab] = useState<(typeof TABS)[number]>("All");
  const [failed, setFailed] = useState("");
  const { busy, error, message, run, setError } = useAction();
  const balance = wallet?.balance ?? 0;
  const txns = useMemo(() => wallet?.txns ?? [], [wallet]);

  const filtered = useMemo(() => {
    if (tab === "Top-ups") return txns.filter((t) => t.kind === "topup" || (t.type === "credit" && t.label.toLowerCase().includes("top")));
    if (tab === "Payments") return txns.filter((t) => t.type === "debit");
    if (tab === "Refunds") return txns.filter((t) => t.kind === "refund" || t.label.toLowerCase().includes("refund"));
    return txns;
  }, [tab, txns]);

  const lastPayment = txns.find((t) => t.type === "debit");
  const lastRefund = txns.find((t) => t.kind === "refund");

  async function go() {
    setFailed("");
    if (!Number.isFinite(amount) || amount < TOPUP_MIN || amount > TOPUP_MAX) {
      setError(`Enter an amount between ${formatRs(TOPUP_MIN)} and ${formatRs(TOPUP_MAX)}.`);
      setFailed(`Failure: top-up of ${formatRs(amount || 0)} was not processed. Balance unchanged.`);
      return;
    }
    await run("topup", () => requestTopUp(amount, method), (r) => `Success: ${r.ref} · ${formatRs(r.amount)} added · New balance ${formatRs(r.balance)}.`);
  }

  function exportStatement() {
    const rows = ["Reference,Date,Description,Type,Amount", ...txns.map((t) => `${t.ref ?? t.id},${t.createdAt ?? t.at},"${t.label}",${t.type},${t.amount}`)];
    downloadText("jeats-wallet-statement.csv", rows.join("\n"), "text/csv");
  }

  return (
    <div>
      <PageIntro
        crumb="Customer / Wallet"
        title="A little balance for your break."
        subtitle={
          pay === "payhere"
            ? "Top up, pay and get refunds."
            : pay === "unavailable"
              ? "Pay for meals and get refunds from your balance. Online top-ups aren't available yet."
              : "Manage simulated top-ups, payments and refunds. No money is charged."
        }
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,0.95fr)_minmax(0,1.05fr)]">
        <div className="min-w-0 space-y-6">
          <section className="ws-hero p-6 sm:p-7">
            <div className="flex items-center justify-between gap-3">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-white/75">
                <WalletIcon aria-hidden className="h-4 w-4 text-[#8fe3a8]" /> Available wallet balance
              </h2>
              <span className="rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] font-semibold text-white/80">J Eats wallet</span>
            </div>
            <p className="num mt-3 font-display text-[2.75rem] font-extrabold leading-none tracking-[-0.03em] text-white sm:text-[3.25rem]">{formatRs(wallet?.available ?? balance)}</p>
            {!!wallet?.riderFeeHeld && (
              <p className="mt-1 text-sm text-white/80">
                {formatRs(wallet.riderFeeHeld)} set aside for rider fees on your deliveries (balance {formatRs(balance)}). It frees up
                24 hours after delivery. Pay your rider in cash.
              </p>
            )}
            <p className="mt-2 text-sm text-white/60">{pay === "demo" ? "Updated live · demo balance" : "Updated live"}</p>
            {lastPayment && (
              <p className="hero-stat mt-5 flex items-center gap-2 px-3 py-2.5 text-sm text-white/85">
                <ArrowUpRight aria-hidden className="h-4 w-4 shrink-0 text-white/60" />
                <span className="min-w-0">Last payment: {lastPayment.label} · {formatRs(lastPayment.amount)} · {formatWhen(lastPayment.createdAt, lastPayment.at)}</span>
              </p>
            )}
          </section>
          <Panel title="Top up" description={`Between ${formatRs(TOPUP_MIN)} and ${formatRs(TOPUP_MAX)}`} icon={PlusCircle}>
            <label className="text-sm font-semibold" htmlFor="topup-amount">Top-up amount · Rs.</label>
            <input
              id="topup-amount"
              className="field mt-1.5 font-display text-lg font-bold"
              type="number"
              min={TOPUP_MIN}
              max={TOPUP_MAX}
              step={100}
              value={Number.isFinite(amount) ? amount : ""}
              onChange={(e) => setAmount(Number(e.target.value))}
            />
            <div className="mt-3 flex flex-wrap gap-2">
              {PRESETS.map((p) => (
                <Button key={p} size="sm" variant={amount === p ? "primary" : "outline"} onClick={() => setAmount(p)}>
                  {formatRs(p)}
                </Button>
              ))}
            </div>
            <p className="mt-4 text-sm font-semibold">Method</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {methods.map((m) => (
                <Button key={m} size="sm" variant={method === m ? "soft" : "outline"} onClick={() => setMethod(m)}>
                  {m}
                </Button>
              ))}
            </div>
            {!canTopUp && <p className="note-warn mt-4 rounded-xl px-3 py-2 text-sm">{PAYMENTS_UNAVAILABLE}</p>}
            <Button className="mt-4" onClick={() => void go()} disabled={busy === "topup" || !canTopUp}>
              {busy === "topup" ? (pay === "payhere" ? "Opening PayHere…" : pay === "demo" ? "Contacting demo gateway…" : "Processing…") : `Top up ${formatRs(Number.isFinite(amount) ? amount : 0)}`}
            </Button>
            {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
          </Panel>
          {pay === "demo" && (
          <Panel title="Hosted secure sandbox" icon={ShieldCheck} actions={<Badge tone="warn">Provider not connected</Badge>}>
            <p className="text-sm text-muted">
              Empty provider-managed fields. J Eats does not store raw card details. Top-ups above are simulated and no payment is processed.
            </p>
            <input className="field mt-3" disabled placeholder="Hosted field unavailable" />
            <div className="mt-2 grid grid-cols-2 gap-2">
              <input className="field" disabled placeholder="Expiry" />
              <input className="field" disabled placeholder="Security code" />
            </div>
            <Button className="mt-3" variant="outline" disabled>
              Pay with provider
            </Button>
          </Panel>
          )}
        </div>
        <div className="min-w-0 space-y-6">
          <Panel
            title="Transaction history"
            icon={Receipt}
            flush
            actions={
              <Button size="sm" variant="outline" onClick={exportStatement} disabled={!txns.length}>
                <Download aria-hidden className="h-4 w-4" /> Export CSV
              </Button>
            }
          >
            <div className="border-b border-border px-5 py-3">
              <PillTabs label="Transaction types" value={tab} onChange={setTab} options={TABS.map((t) => ({ value: t, label: t }))} />
            </div>
            {filtered.length === 0 ? (
              <EmptyState icon={Receipt} title="No transactions here yet" />
            ) : (
              <ul className="divide-y divide-border">
                {filtered.map((t) => (
                  <li key={t.id} className="flex items-center gap-3 px-5 py-3.5">
                    <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-full ${t.type === "credit" ? "bg-brand-soft text-brand" : "bg-surface-2 text-muted"}`}>
                      {t.type === "credit" ? <ArrowDownLeft aria-hidden className="h-4 w-4" /> : <ArrowUpRight aria-hidden className="h-4 w-4" />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-semibold">{t.label}</span>
                      <span className="block truncate text-xs text-muted">
                        {(t.ref ?? t.id).toUpperCase()} · {formatWhen(t.createdAt, t.at)}
                      </span>
                    </span>
                    <span className={`num whitespace-nowrap text-sm font-bold ${t.type === "credit" ? "text-brand" : ""}`}>
                      {t.type === "credit" ? "+" : "−"} {formatRs(t.amount)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title="Provider status" icon={Activity}>
            {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
            {failed && <p className="note-danger mt-2 rounded-xl px-3 py-2 text-sm">{failed}</p>}
            {lastRefund ? (
              <p className="note-ok mt-2 rounded-xl px-3 py-2 text-sm">
                Refund: {lastRefund.label} · {formatRs(lastRefund.amount)} returned to your wallet.
              </p>
            ) : (
              <p className="mt-2 text-sm text-muted">Refunds for cancelled wallet orders appear here automatically.</p>
            )}
            {!message && !failed && <p className="mt-2 text-sm text-muted">Top up above to see a gateway confirmation.</p>}
          </Panel>
        </div>
      </div>
    </div>
  );
}
