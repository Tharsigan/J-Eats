"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { ApiRequired, EmptyState } from "@/components/ui/Panel";
import { HandCoins } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { isLive } from "@/lib/api/client";
import {
  approveRiderFeeClaim,
  confirmRiderFeeClaim,
  listRiderCompensations,
  listRiderFeeClaims,
  rejectRiderFeeClaim,
  riderFeeClaimSummary,
} from "@/lib/api/finance";
import { useAction, useApi } from "@/lib/hooks/useApi";
import type { RiderFeeClaim } from "@/lib/types";
import { formatRs, formatWhen } from "@/lib/utils";
import { useState } from "react";

const FILTERS: { id: RiderFeeClaim["status"] | undefined; label: string }[] = [
  { id: "open", label: "Waiting" },
  { id: "approved", label: "Approved" },
  { id: "rejected", label: "Rejected" },
  { id: undefined, label: "All" },
];

const VIA: Record<string, string> = {
  cash: "paid in cash",
  wallet: "from the customer's wallet",
  cafeteria: "charged to the cafeteria",
};

/** What riders are owed: unpaid cash fees at the door and cancellation compensation (charges.py, 13 Dec 2026).
 * A cafeteria that cancels after a rider accepted pays 100% of the delivery fee from its J Eats balance; if that
 * balance is short, it is recorded here as outstanding. Nothing is taken from a wallet on its own. */
export default function RiderFeesPage() {
  const [status, setStatus] = useState<RiderFeeClaim["status"] | undefined>("open");
  const { data: claims, error: loadError, reload } = useApi(() => listRiderFeeClaims(status), [status]);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [refs, setRefs] = useState<Record<string, string>>({});
  const { data: totals, reload: reloadTotals } = useApi(() => riderFeeClaimSummary(), []);
  const { data: comps, reload: reloadComps } = useApi(() => listRiderCompensations(), []);
  const done = (r: unknown) => {
    if (r) {
      reload();
      reloadTotals();
      reloadComps();
    }
  };
  const { busy, error, message, run } = useAction();

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Admin / Rider charges"
        title="Riders who weren't paid."
        subtitle="Unpaid cash fees at the door and cancellation compensation. When a cafeteria cancels after a rider accepted, the rider gets 100% of the delivery fee from the cafeteria's J Eats balance; if that balance is short it shows here as outstanding. Nothing is taken from a wallet automatically. Confirmed customer charges pause that customer's new orders until settled."
      />
      {totals && (
        <p className="text-sm text-muted">
          Cancellation charges: {totals.cancellation.pendingReview.count} to review · {totals.cancellation.outstanding.count} outstanding (
          {formatRs(totals.cancellation.outstanding.amount)}) · {formatRs(totals.cancellation.riderPaid.amount)} paid to riders. Unpaid cash fees:{" "}
          {totals.unpaid_cash.pendingReview.count + totals.unpaid_cash.outstanding.count} open · {formatRs(totals.unpaid_cash.riderPaid.amount)}{" "}
          recovered.
        </p>
      )}
      {!!comps?.length && (
        <details className="panel text-sm">
          <summary className="font-semibold">Cancellation compensation ({comps.length})</summary>
          <div className="mt-2 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Cafeteria</th>
                  <th>Rider</th>
                  <th>Delivery fee</th>
                  <th>Compensation (100%)</th>
                  <th>Cafeteria debit</th>
                  <th>Rider wallet</th>
                  <th>Reason</th>
                  <th>Reference</th>
                  <th>When</th>
                </tr>
              </thead>
              <tbody>
                {comps.map((r) => (
                  <tr key={r.orderId}>
                    <td>{r.orderId}</td>
                    <td>{r.cafeteria ?? r.cafeteriaId}</td>
                    <td>{r.rider ?? r.riderId}</td>
                    <td>{formatRs(r.deliveryFee)}</td>
                    <td>
                      {formatRs(r.compensation)}
                      {r.payer === "customer" ? " (customer charge)" : ""}
                    </td>
                    <td>{r.cafeteriaDebit}</td>
                    <td>{r.riderCredit}</td>
                    <td>{r.reason ?? ""}</td>
                    <td>
                      {r.reference ?? ""}
                      {r.settleReference ? ` · ${r.settleReference}` : ""}
                    </td>
                    <td>{formatWhen(r.settledAt ?? r.at ?? "")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      {!isLive("admin") && <ApiRequired>Unpaid fee reports need the J Eats API (the browser demo has no ledger).</ApiRequired>}
      <div className="pill-tabs">
        {FILTERS.map((f) => (
          <button key={f.label} type="button" className="pill-tab" aria-pressed={status === f.id} onClick={() => setStatus(f.id)}>
            {f.label}
          </button>
        ))}
      </div>
      {(error || loadError) && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error || loadError}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      {claims?.length === 0 && (
        <div className="panel">
          <EmptyState icon={HandCoins} title="No reports here" />
        </div>
      )}
      {(claims ?? []).map((c) => (
        <Card key={c.id} className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-semibold">
              {c.orderId} · {formatRs(c.amount)}{" "}
              <Badge tone={c.status === "open" ? "warn" : c.status === "approved" ? "brand" : "muted"}>{c.status}</Badge>
            </p>
            <p className="text-xs text-muted">{formatWhen(c.createdAt ?? "")}</p>
          </div>
          {c.origin === "cancellation" ? (
            <p className="text-sm">
              {c.payer === "cafeteria" ? "Cafeteria cancelled after the rider accepted; its J Eats balance was too low." : "Cancellation charge:"}{" "}
              <b>{c.payer === "cafeteria" ? "The cafeteria" : (c.customerName ?? c.customerId)}</b> owes rider <b>{c.courierName ?? c.courierId}</b>{" "}
              {formatRs(c.amount)}
              {c.feeBasis !== undefined ? ` (100% of the ${formatRs(c.feeBasis)} delivery fee)` : ""}.
            </p>
          ) : (
            <p className="text-sm">
              Rider <b>{c.courierName ?? c.courierId}</b> says <b>{c.customerName ?? c.customerId}</b> didn&apos;t pay the cash fee.
              {c.note ? ` “${c.note}”` : ""}
            </p>
          )}
          {c.confirmedAt && c.status === "open" && <Badge tone="warn">Confirmed · new orders paused</Badge>}
          {c.status === "open" ? (
            <>
              {c.payer !== "cafeteria" && (
                <p className="text-xs text-muted">
                  Customer&apos;s wallet now: {formatRs(c.customerBalance ?? 0)} (only used if the customer agrees)
                </p>
              )}
              <input
                className="field"
                placeholder="Note (needed to reject)"
                value={notes[c.id] ?? ""}
                onChange={(e) => setNotes({ ...notes, [c.id]: e.target.value })}
              />
              <input
                className="field"
                placeholder="Cash receipt / reference (needed for cash)"
                value={refs[c.id] ?? ""}
                onChange={(e) => setRefs({ ...refs, [c.id]: e.target.value })}
              />
              <div className="flex flex-wrap gap-2">
                {!c.confirmedAt && c.payer !== "cafeteria" && (
                  <Button
                    variant="outline"
                    disabled={!!busy}
                    onClick={() => void run(`c${c.id}`, () => confirmRiderFeeClaim(c.id, notes[c.id] ?? ""), "Charge confirmed.").then(done)}
                  >
                    Confirm owed
                  </Button>
                )}
                <Button
                  disabled={!!busy || !(refs[c.id] ?? "").trim()}
                  onClick={() =>
                    void run(
                      c.id,
                      () => approveRiderFeeClaim(c.id, "cash", refs[c.id] ?? "", notes[c.id] ?? ""),
                      `${formatRs(c.amount)} paid to the rider.`,
                    ).then(done)
                  }
                >
                  Paid in cash · pay the rider
                </Button>
                {c.payer !== "cafeteria" && (
                  <Button
                    variant="outline"
                    disabled={!!busy || (c.customerBalance ?? 0) < c.amount}
                    onClick={() =>
                      void run(
                        `w${c.id}`,
                        () => approveRiderFeeClaim(c.id, "wallet", "", notes[c.id] ?? ""),
                        `${formatRs(c.amount)} paid to the rider.`,
                      ).then(done)
                    }
                  >
                    From wallet (customer agreed)
                  </Button>
                )}
                {c.origin === "cancellation" && (
                  <Button
                    variant="outline"
                    disabled={!!busy}
                    onClick={() =>
                      void run(`f${c.id}`, () => approveRiderFeeClaim(c.id, "cafeteria", "", notes[c.id] ?? ""), "Charged to the cafeteria.").then(
                        done,
                      )
                    }
                  >
                    {c.payer === "cafeteria" ? "Take from the cafeteria's balance" : "Charge the cafeteria"}
                  </Button>
                )}
                <Button
                  variant="outline"
                  disabled={!!busy || !(notes[c.id] ?? "").trim()}
                  onClick={() => void run(`r${c.id}`, () => rejectRiderFeeClaim(c.id, notes[c.id] ?? ""), "Rejected. Nothing moved.").then(done)}
                >
                  Reject
                </Button>
              </div>
            </>
          ) : (
            <p className="text-xs text-muted">
              {c.status === "approved"
                ? `Paid to the rider${c.settledVia ? ` · ${VIA[c.settledVia]}` : ""}${c.settleReference ? ` (${c.settleReference})` : ""}`
                : "Rejected, nothing moved"}
              {c.resolvedAt ? ` · ${formatWhen(c.resolvedAt)}` : ""}
              {c.resolveNote ? ` · ${c.resolveNote}` : ""}
            </p>
          )}
          {!!c.history?.length && (
            <details className="text-xs text-muted">
              <summary>History</summary>
              {c.history.map((h, i) => (
                <p key={i}>
                  {h.at ? formatWhen(h.at) : ""} · {h.action} · {formatRs(h.amount)}
                  {h.via ? ` · ${VIA[h.via] ?? h.via}` : ""} · {h.from ?? "new"} → {h.to}
                  {h.by ? ` · by ${h.by}` : ""}
                  {h.reason ? ` · ${h.reason}` : ""}
                </p>
              ))}
            </details>
          )}
        </Card>
      ))}
    </div>
  );
}
