"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { StatCard } from "@/components/ui/StatCard";
import {
  approvePayout,
  createPromo,
  getFinanceSummary,
  listPayouts,
  listPromos,
  listSettlements,
  listVendorFinance,
  reconcileLedger,
  rejectPayout,
  setCommission,
  settleVendor,
  updatePromo,
  type FinanceRange,
  type PayoutRequest,
  type Promo,
  type PromoKind,
  type ReconcileResult,
  type VendorFinance,
} from "@/lib/api/finance";
import { isLive } from "@/lib/api/client";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { formatRs, formatWhen } from "@/lib/utils";
import { useState } from "react";

const RANGES: { id: FinanceRange; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "week", label: "This week" },
  { id: "month", label: "This month" },
  { id: "all", label: "All time" },
];

function Notes({ error, message }: { error?: string; message?: string }) {
  return (
    <>
      {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
      {message && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{message}</p>}
    </>
  );
}

// ---------------------------------------------------------------- summary + ledger check
function Summary() {
  const [range, setRange] = useState<FinanceRange>("month");
  const { data: s, error } = useApi(() => getFinanceSummary(range), [range]);
  const [check, setCheck] = useState<ReconcileResult | null>(null);
  const action = useAction();

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        {RANGES.map((r) => (
          <Button key={r.id} size="sm" variant={range === r.id ? "soft" : "outline"} onClick={() => setRange(r.id)}>
            {r.label}
          </Button>
        ))}
      </div>
      {error && <Card className="note-danger text-sm">{error}</Card>}
      {s && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Food sales" value={formatRs(s.sales.total)} hint={`${s.sales.deliveredOrders} delivered order${s.sales.deliveredOrders === 1 ? "" : "s"} · cash ${formatRs(s.sales.cash)}`} />
            <StatCard
              label="J Eats revenue"
              value={formatRs(s.platformRevenue)}
              hint={s.commissionEnabled ? `Commission ${formatRs(s.commission)}` : `No commission is charged · net after riders and discounts ${formatRs(s.platformNet)}`}
            />
            <StatCard label="Owed to cafeterias" value={formatRs(s.balances.owedToCafeterias)} hint={`Settled in range ${formatRs(s.settlements)}`} />
            <StatCard label="Rider payouts waiting" value={formatRs(s.pending.payoutAmount)} hint={`${s.pending.payoutRequests} request${s.pending.payoutRequests === 1 ? "" : "s"}`} />
          </div>
          <Card className="grid gap-2 text-sm sm:grid-cols-3">
            <p className="flex justify-between gap-2"><span className="text-muted">Discounts given</span><span>{formatRs(s.discounts)}</span></p>
            <p className="flex justify-between gap-2"><span className="text-muted">Refunds</span><span>{formatRs(s.refunds)}</span></p>
            <p className="flex justify-between gap-2"><span className="text-muted">Wallet top-ups</span><span>{formatRs(s.topups)}</span></p>
            <p className="flex justify-between gap-2"><span className="text-muted">Delivery fees collected for riders</span><span>{formatRs(s.deliveryFees)}</span></p>
            <p className="flex justify-between gap-2"><span className="text-muted">Rider earnings</span><span>{formatRs(s.riderEarnings)}</span></p>
            <p className="flex justify-between gap-2"><span className="text-muted">Rider withdrawals paid</span><span>{formatRs(s.withdrawals)}</span></p>
            <p className="flex justify-between gap-2"><span className="text-muted">Stall donations</span><span>{formatRs(s.donations)}</span></p>
            <p className="flex justify-between gap-2"><span className="text-muted">Customer wallets hold</span><span>{formatRs(s.balances.customerWallets)}</span></p>
            <p className="flex justify-between gap-2"><span className="text-muted">Rider wallets hold</span><span>{formatRs(s.balances.riderWallets)}</span></p>
            <p className="flex justify-between gap-2"><span className="text-muted">Cafeterias owe (cash commission)</span><span>{formatRs(s.balances.owedByCafeterias)}</span></p>
          </Card>
        </>
      )}
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-bold">Ledger check</h2>
            <p className="text-sm text-muted">Checks every wallet, cafeteria, stall and platform balance against the money ledger.</p>
          </div>
          <Button size="sm" variant="soft" disabled={action.busy === "check"} onClick={() => void action.run("check", reconcileLedger).then((r) => r && setCheck(r))}>
            {action.busy === "check" ? "Checking…" : "Run check"}
          </Button>
        </div>
        {!check && s && (
          <p className="mt-2 text-sm">
            Last summary: {s.reconciliation.checked} balances checked ·{" "}
            {s.reconciliation.ok ? <Badge tone="soft">All match</Badge> : <Badge tone="danger">{s.reconciliation.problems} problem(s)</Badge>}
          </p>
        )}
        {check && (
          <div className="mt-2 space-y-1 text-sm">
            <p>
              {check.checked} balances checked {formatWhen(check.checkedAt)} ·{" "}
              {check.ok ? <Badge tone="soft">All match</Badge> : <Badge tone="danger">{check.problems.length} problem(s)</Badge>}
            </p>
            {check.problems.map((p, i) => (
              <p key={i} className="text-danger">
                {p.name ?? p.account} · {p.check.replaceAll("_", " ")}
                {p.difference !== undefined && ` · off by ${formatRs(p.difference)}`}
              </p>
            ))}
          </div>
        )}
        <Notes error={action.error} />
      </Card>
    </>
  );
}

// ---------------------------------------------------------------- rider payouts
function PayoutRow({ p }: { p: PayoutRequest }) {
  const [reference, setReference] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("Bank details could not be verified");
  const { busy, error, message, run } = useAction();
  const short = p.walletBalance !== undefined && p.walletBalance < p.amount;

  return (
    <div className="border-t border-border py-3 first:border-t-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="font-semibold">
            {p.courierName ?? p.courierId} · {formatRs(p.amount)}
          </p>
          <p className="text-xs text-muted">
            Asked {formatWhen(p.requestedAt)}
            {p.walletBalance !== undefined && ` · wallet holds ${formatRs(p.walletBalance)}`}
          </p>
          {short && <p className="text-xs text-danger">The wallet holds less than the request. Reject it so the rider can ask again.</p>}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            className="field h-9 w-44"
            placeholder="Bank reference (optional)"
            value={reference}
            onChange={(e) => setReference(e.target.value)}
            aria-label={`Bank reference for ${p.courierName ?? p.courierId}`}
          />
          <Button
            size="sm"
            disabled={!!busy || short}
            onClick={() => void run("approve", () => approvePayout(p.id, reference), (r) => `Paid ${formatRs(r.amount)} to ${r.courierName ?? "the rider"}.`)}
          >
            {busy === "approve" ? "Approving…" : "Approve & mark paid"}
          </Button>
          <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => setRejecting((v) => !v)}>
            Reject
          </Button>
        </div>
      </div>
      {rejecting && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <input className="field h-9 max-w-sm" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Reason for rejecting" />
          <Button size="sm" variant="danger" disabled={!!busy || !reason.trim()} onClick={() => void run("reject", () => rejectPayout(p.id, reason), "Payout request rejected. The rider was told why.")}>
            Confirm reject
          </Button>
        </div>
      )}
      <Notes error={error} message={message} />
    </div>
  );
}

function Payouts() {
  const { data: pending } = useApi(() => listPayouts("pending"));
  const [showAll, setShowAll] = useState(false);
  const { data: all } = useApi(() => (showAll ? listPayouts() : Promise.resolve([] as PayoutRequest[])), [showAll]);
  const decided = (all ?? []).filter((p) => p.status !== "pending");

  return (
    <Card id="payouts">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-bold">Rider payout requests</h2>
        <Button size="sm" variant="outline" onClick={() => setShowAll((v) => !v)}>
          {showAll ? "Hide history" : "Show history"}
        </Button>
      </div>
      <p className="mt-1 text-sm text-muted">Make the bank transfer first, then approve. The amount leaves the rider&apos;s wallet when you approve.</p>
      <div className="mt-2">
        {pending?.length === 0 && <p className="text-sm text-muted">No payout requests waiting.</p>}
        {pending?.map((p) => <PayoutRow key={p.id} p={p} />)}
      </div>
      {showAll && (
        <div className="mt-3 space-y-1 border-t border-border pt-3 text-sm">
          {decided.length === 0 && <p className="text-muted">No approved or rejected requests yet.</p>}
          {decided.map((p) => (
            <p key={p.id} className="flex flex-wrap justify-between gap-2">
              <span>
                {p.courierName ?? p.courierId} · {formatRs(p.amount)}{" "}
                <Badge tone={p.status === "approved" ? "soft" : "danger"}>{p.status}</Badge>
              </span>
              <span className="text-muted">
                {p.bankReference ?? p.rejectReason ?? ""} {p.decidedAt && `· ${formatWhen(p.decidedAt)}`}
              </span>
            </p>
          ))}
        </div>
      )}
    </Card>
  );
}

// ---------------------------------------------------------------- cafeterias
function VendorRow({ v }: { v: VendorFinance }) {
  const [rate, setRate] = useState(String(v.commissionRate));
  const [paying, setPaying] = useState(false);
  const [amount, setAmount] = useState(String(Math.max(0, v.balance)));
  const [reference, setReference] = useState("");
  const [method, setMethod] = useState<"bank" | "cash">("bank");
  const { busy, error, message, run } = useAction();

  return (
    <>
      <tr className="border-t border-border align-middle">
        <td className="px-4 py-3 font-medium">{v.vendorName}</td>
        <td>{v.deliveredOrders}</td>
        <td>{formatRs(v.earned)}</td>
        <td>{formatRs(v.commission)}</td>
        <td>{formatRs(v.settled)}</td>
        <td className={v.balance < 0 ? "text-danger" : "font-semibold"}>{formatRs(v.balance)}</td>
        <td>
          {!v.commissionEnabled ? (
            <span className="text-muted" title="J Eats charges cafeterias no commission.">0%</span>
          ) : (
          <span className="flex items-center gap-1">
            <input
              className="field h-9 w-16"
              type="number"
              min={0}
              max={50}
              step="0.5"
              value={rate}
              aria-label={`Commission percent for ${v.vendorName}`}
              onChange={(e) => setRate(e.target.value)}
            />
            %
            {Number(rate) !== v.commissionRate && (
              <Button
                size="sm"
                variant="soft"
                disabled={!!busy}
                onClick={() => void run("rate", () => setCommission(v.vendorId, Number(rate)), `${v.vendorName}: ${rate}% commission on new orders.`)}
              >
                Save
              </Button>
            )}
          </span>
          )}
        </td>
        <td className="pr-4">
          <Button size="sm" variant="outline" disabled={v.balance <= 0} onClick={() => setPaying((x) => !x)}>
            {paying ? "Close" : "Record payment"}
          </Button>
        </td>
      </tr>
      {(paying || error || message) && (
        <tr>
          <td colSpan={8} className="px-4 pb-3">
            {paying && (
              <div className="flex flex-wrap items-center gap-2">
                <label className="flex items-center gap-1 text-sm">
                  Rs.
                  <input className="field h-9 w-28" type="number" min={1} value={amount} onChange={(e) => setAmount(e.target.value)} aria-label="Amount paid" />
                </label>
                <select className="field h-9 w-28" value={method} onChange={(e) => setMethod(e.target.value as "bank" | "cash")} aria-label="Payment method">
                  <option value="bank">Bank</option>
                  <option value="cash">Cash</option>
                </select>
                <input className="field h-9 w-48" placeholder="Reference (optional)" value={reference} onChange={(e) => setReference(e.target.value)} />
                <Button
                  size="sm"
                  disabled={!!busy || !(Number(amount) > 0)}
                  onClick={() =>
                    void run(
                      "settle",
                      () => settleVendor(v.vendorId, { amount: Number(amount), reference: reference.trim() || undefined, method }),
                      (s) => `Recorded ${formatRs(s.amount)} paid to ${v.vendorName}.`,
                    ).then((r) => r && setPaying(false))
                  }
                >
                  {busy === "settle" ? "Saving…" : "Save payment"}
                </Button>
              </div>
            )}
            <Notes error={error} message={message} />
          </td>
        </tr>
      )}
    </>
  );
}

function Cafeterias() {
  const { data: vendors } = useApi(listVendorFinance);
  const { data: settlements } = useApi(listSettlements);
  return (
    <>
      <Card className="overflow-x-auto p-0" id="cafeterias">
        <div className="px-4 pt-4">
          <h2 className="font-bold">Cafeteria balances and commission</h2>
          <p className="text-sm text-muted">A commission change applies to orders placed from now on. Record a payment after you pay a cafeteria.</p>
        </div>
        <table className="mt-3 w-full text-left text-sm">
          <thead className="bg-bg text-muted">
            <tr>
              <th className="px-4 py-3 font-medium">Cafeteria</th>
              <th className="font-medium">Orders</th>
              <th className="font-medium">Earned</th>
              <th className="font-medium">Commission</th>
              <th className="font-medium">Paid out</th>
              <th className="font-medium">Owed now</th>
              <th className="font-medium">Rate</th>
              <th className="pr-4 font-medium" />
            </tr>
          </thead>
          <tbody>
            {(vendors ?? []).map((v) => (
              <VendorRow key={`${v.vendorId}-${v.commissionRate}-${v.balance}`} v={v} />
            ))}
          </tbody>
        </table>
      </Card>
      <Card>
        <h2 className="font-bold">Payments to cafeterias</h2>
        {settlements?.length === 0 && <p className="mt-2 text-sm text-muted">No payments recorded yet.</p>}
        <div className="mt-2 space-y-1 text-sm">
          {(settlements ?? []).slice(0, 50).map((s) => (
            <p key={s.id} className="flex flex-wrap justify-between gap-2">
              <span>
                {s.vendorName ?? s.vendorId} · {formatRs(s.amount)} · {s.method}
                {s.reference && ` · ${s.reference}`}
              </span>
              <span className="text-muted">{formatWhen(s.createdAt)}</span>
            </p>
          ))}
        </div>
      </Card>
    </>
  );
}

// ---------------------------------------------------------------- promo codes
const KINDS: { id: PromoKind; label: string }[] = [
  { id: "percent", label: "Percent off" },
  { id: "fixed", label: "Rupees off" },
  { id: "free_delivery", label: "Free delivery" },
];

function describe(p: Promo) {
  const off = p.kind === "percent" ? `${p.value}% off${p.maxDiscount ? ` (max ${formatRs(p.maxDiscount)})` : ""}` : p.kind === "fixed" ? `${formatRs(p.value)} off` : "Free delivery";
  const rules = [
    p.minSubtotal ? `min ${formatRs(p.minSubtotal)}` : "",
    p.firstOrderOnly ? "first order only" : "",
    p.perUserLimit ? `${p.perUserLimit} per customer` : "",
    p.maxUses ? `${p.maxUses} uses in total` : "",
    p.endsAt ? `ends ${formatWhen(p.endsAt)}` : "",
  ].filter(Boolean);
  return [off, ...rules].join(" · ");
}

const EMPTY_PROMO = { code: "", description: "", kind: "percent" as PromoKind, value: 10, maxDiscount: "", minSubtotal: 0, firstOrderOnly: false, maxUses: "", endsAt: "" };

function Promos() {
  const { data: promos } = useApi(listPromos);
  const [form, setForm] = useState(EMPTY_PROMO);
  const [open, setOpen] = useState(false);
  const { busy, error, message, run } = useAction();
  const set = <K extends keyof typeof EMPTY_PROMO>(k: K, v: (typeof EMPTY_PROMO)[K]) => setForm((f) => ({ ...f, [k]: v }));

  async function create() {
    const made = await run(
      "create",
      () =>
        createPromo({
          code: form.code.trim().toUpperCase(),
          description: form.description.trim(),
          kind: form.kind,
          value: form.kind === "free_delivery" ? 0 : Number(form.value),
          maxDiscount: form.kind === "percent" && form.maxDiscount ? Number(form.maxDiscount) : null,
          minSubtotal: Number(form.minSubtotal) || 0,
          firstOrderOnly: form.firstOrderOnly,
          maxUses: form.maxUses ? Number(form.maxUses) : null,
          endsAt: form.endsAt ? new Date(`${form.endsAt}T23:59:00`).toISOString() : null,
        }),
      (p) => `${p.code} created. Customers can use it at checkout now.`,
    );
    if (made) {
      setForm(EMPTY_PROMO);
      setOpen(false);
    }
  }

  return (
    <Card id="promos">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-bold">Promo codes</h2>
        <Button size="sm" onClick={() => setOpen((v) => !v)}>
          {open ? "Close form" : "+ New promo code"}
        </Button>
      </div>
      {open && (
        <form
          className="mt-3 grid gap-3 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            void create();
          }}
        >
          <label className="text-sm font-semibold">
            Code
            <input className="field mt-1 uppercase" required maxLength={20} value={form.code} onChange={(e) => set("code", e.target.value.replace(/[^a-zA-Z0-9]/g, ""))} />
          </label>
          <label className="text-sm font-semibold">
            Kind
            <select className="field mt-1" value={form.kind} onChange={(e) => set("kind", e.target.value as PromoKind)}>
              {KINDS.map((k) => (
                <option key={k.id} value={k.id}>
                  {k.label}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm font-semibold sm:col-span-2">
            Description customers see
            <input className="field mt-1" required maxLength={160} value={form.description} onChange={(e) => set("description", e.target.value)} />
          </label>
          {form.kind !== "free_delivery" && (
            <label className="text-sm font-semibold">
              {form.kind === "percent" ? "Percent off" : "Rupees off"}
              <input className="field mt-1" type="number" min={1} max={form.kind === "percent" ? 100 : undefined} value={form.value} onChange={(e) => set("value", Number(e.target.value))} />
            </label>
          )}
          {form.kind === "percent" && (
            <label className="text-sm font-semibold">
              Max discount (Rs., optional)
              <input className="field mt-1" type="number" min={1} value={form.maxDiscount} onChange={(e) => set("maxDiscount", e.target.value)} />
            </label>
          )}
          <label className="text-sm font-semibold">
            Minimum meal subtotal (Rs.)
            <input className="field mt-1" type="number" min={0} value={form.minSubtotal} onChange={(e) => set("minSubtotal", Number(e.target.value))} />
          </label>
          <label className="text-sm font-semibold">
            Total uses allowed (optional)
            <input className="field mt-1" type="number" min={1} value={form.maxUses} onChange={(e) => set("maxUses", e.target.value)} />
          </label>
          <label className="text-sm font-semibold">
            Last day (optional)
            <input className="field mt-1" type="date" value={form.endsAt} onChange={(e) => set("endsAt", e.target.value)} />
          </label>
          <label className="flex items-center gap-2 text-sm font-semibold">
            <input type="checkbox" checked={form.firstOrderOnly} onChange={(e) => set("firstOrderOnly", e.target.checked)} />
            First order only
          </label>
          <div className="sm:col-span-2">
            <Button type="submit" disabled={busy === "create"}>
              {busy === "create" ? "Saving…" : "Create promo code"}
            </Button>
          </div>
        </form>
      )}
      <Notes error={error} message={message} />
      <div className="mt-3">
        {promos?.length === 0 && <p className="text-sm text-muted">No promo codes yet.</p>}
        {(promos ?? []).map((p) => (
          <div key={p.code} className="flex flex-wrap items-center justify-between gap-2 border-t border-border py-3 first:border-t-0">
            <div>
              <p className="font-semibold">
                {p.code} {p.active ? <Badge tone="soft">Active</Badge> : <Badge tone="muted">Off</Badge>}
              </p>
              <p className="text-sm">{p.description}</p>
              <p className="text-xs text-muted">
                {describe(p)} · used {p.uses} time{p.uses === 1 ? "" : "s"}
              </p>
            </div>
            <Button
              size="sm"
              variant={p.active ? "outline" : "soft"}
              disabled={!!busy}
              onClick={() => void run(p.code, () => updatePromo(p.code, { active: !p.active }), `${p.code} ${p.active ? "turned off" : "turned on"}.`)}
            >
              {p.active ? "Turn off" : "Turn on"}
            </Button>
          </div>
        ))}
      </div>
    </Card>
  );
}

export default function FinancePage() {
  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Admin / Finance"
        title="Who is owed what."
        subtitle="Revenue, rider payouts, cafeteria settlements, commission and promo codes, straight from the money ledger."
      />
      {isLive("admin") ? (
        <>
          <Summary />
          <Payouts />
          <Cafeterias />
          <Promos />
        </>
      ) : (
        <Card className="text-sm text-muted">
          Finance reads the money ledger in MariaDB, so it needs the J Eats API. Run the Flask server and set
          NEXT_PUBLIC_USE_MOCKS=false in .env.local.
        </Card>
      )}
    </div>
  );
}
