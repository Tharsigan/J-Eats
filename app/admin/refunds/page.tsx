"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { ApiRequired, EmptyState } from "@/components/ui/Panel";
import { RotateCcw } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { isLive } from "@/lib/api/client";
import { listRefunds, markRefundFailed, markRefundSent } from "@/lib/api/finance";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { REFUND_SOURCE } from "@/lib/settlement";
import type { Refund } from "@/lib/types";
import { formatRs, formatWhen } from "@/lib/utils";
import { useState } from "react";

const FILTERS: { id: Refund["status"] | undefined; label: string }[] = [
  { id: "pending", label: "To do" },
  { id: "failed", label: "Failed" },
  { id: "completed", label: "Done" },
  { id: undefined, label: "All" },
];

/** Refunds and where each one stands (11 Dec 2026). Wallet refunds are instant; card refunds are sent
 * by staff from the gateway's merchant portal; cash paid at a cafeteria counter is the cafeteria's to hand back. */
export default function RefundsPage() {
  const [status, setStatus] = useState<Refund["status"] | undefined>("pending");
  const { data: refunds, error: loadError, reload } = useApi(() => listRefunds(status), [status]);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const { busy, error, message, run } = useAction();

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Admin / Refunds"
        title="Money going back to customers."
        subtitle="Send card refunds from the PayHere merchant portal, then record the reference here. Cash paid at a cafeteria counter is refunded by that cafeteria, which records it on its orders page."
      />
      {!isLive("admin") && <ApiRequired>Refunds need the J Eats API (the browser demo has no ledger).</ApiRequired>}
      <div className="pill-tabs">
        {FILTERS.map((f) => (
          <button key={f.label} type="button" className="pill-tab" aria-pressed={status === f.id} onClick={() => setStatus(f.id)}>
            {f.label}
          </button>
        ))}
      </div>
      {(error || loadError) && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error || loadError}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      {refunds?.length === 0 && <div className="panel"><EmptyState icon={RotateCcw} title="No refunds here" /></div>}
      {(refunds ?? []).map((r) => (
        <Card key={r.id} className="space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex min-w-0 items-start gap-3">
              <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-surface-2 text-muted">
                <RotateCcw aria-hidden className="h-[18px] w-[18px]" />
              </span>
              <div className="min-w-0">
                <p className="flex flex-wrap items-center gap-2 font-display font-bold">
                  {r.orderId} · {r.customerName}
                  <Badge dot tone={r.status === "completed" ? "soft" : r.status === "failed" ? "muted" : "warn"} className="capitalize">{r.status}</Badge>
                </p>
                <p className="text-xs text-muted">{formatWhen(r.createdAt ?? "")}</p>
              </div>
            </div>
            <p className="num font-display text-xl font-extrabold">{formatRs(r.amount)}</p>
          </div>
          <dl className="grid gap-2 rounded-xl bg-surface-2 p-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-subtle">Refunds the</dt>
              <dd>{REFUND_SOURCE[r.source] ?? r.source}{r.paymentRef ? ` ${r.paymentRef}` : ""}</dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-subtle">Back to</dt>
              <dd>The customer&apos;s {r.destination}</dd>
            </div>
            <div>
              <dt className="text-[11px] font-semibold uppercase tracking-[0.08em] text-subtle">Reference</dt>
              <dd>{r.reference ?? "—"}{r.failureReason ? ` · failed: ${r.failureReason}` : ""}</dd>
            </div>
          </dl>
          {r.status !== "completed" && r.source === "online" && (
            <>
              <input
                className="field"
                placeholder="Gateway refund reference, or why it failed"
                value={notes[r.id] ?? ""}
                onChange={(e) => setNotes({ ...notes, [r.id]: e.target.value })}
              />
              <div className="flex flex-wrap gap-2">
                <Button
                  disabled={!!busy || (notes[r.id] ?? "").trim().length < 3}
                  onClick={() => void run(r.id, () => markRefundSent(r.id, notes[r.id] ?? ""), "Card refund recorded as sent.").then((x) => x && reload())}
                >
                  Mark sent
                </Button>
                <Button
                  variant="outline"
                  disabled={!!busy || !(notes[r.id] ?? "").trim()}
                  onClick={() => void run(`f${r.id}`, () => markRefundFailed(r.id, notes[r.id] ?? ""), "Marked failed.").then((x) => x && reload())}
                >
                  Mark failed
                </Button>
              </div>
            </>
          )}
          {r.status === "pending" && r.source === "cafeteria_direct" && (
            <p className="text-xs text-muted">Waiting for the cafeteria to record that it handed the cash back.</p>
          )}
        </Card>
      ))}
    </div>
  );
}
