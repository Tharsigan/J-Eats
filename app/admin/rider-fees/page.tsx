"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { ApiRequired, EmptyState } from "@/components/ui/Panel";
import { HandCoins } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { isLive } from "@/lib/api/client";
import { approveRiderFeeClaim, listRiderFeeClaims, rejectRiderFeeClaim } from "@/lib/api/finance";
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

/** Riders' reports that a customer didn't pay the cash rider fee (11 Dec 2026). */
export default function RiderFeesPage() {
  const [status, setStatus] = useState<RiderFeeClaim["status"] | undefined>("open");
  const { data: claims, error: loadError, reload } = useApi(() => listRiderFeeClaims(status), [status]);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const { busy, error, message, run } = useAction();

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Admin / Unpaid rider fees"
        title="Riders who weren't paid."
        subtitle="Customers pay the rider fee in cash. If a rider reports it wasn't paid, approve to move the fee from the customer's wallet to the rider. J Eats adds and keeps nothing."
      />
      {!isLive("admin") && (
        <ApiRequired>Unpaid fee reports need the J Eats API (the browser demo has no ledger).</ApiRequired>
      )}
      <div className="pill-tabs">
        {FILTERS.map((f) => (
          <button key={f.label} type="button" className="pill-tab" aria-pressed={status === f.id} onClick={() => setStatus(f.id)}>
            {f.label}
          </button>
        ))}
      </div>
      {(error || loadError) && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error || loadError}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      {claims?.length === 0 && <div className="panel"><EmptyState icon={HandCoins} title="No reports here" /></div>}
      {(claims ?? []).map((c) => (
        <Card key={c.id} className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-semibold">
              {c.orderId} · {formatRs(c.amount)}{" "}
              <Badge tone={c.status === "open" ? "warn" : c.status === "approved" ? "brand" : "muted"}>{c.status}</Badge>
            </p>
            <p className="text-xs text-muted">{formatWhen(c.createdAt ?? "")}</p>
          </div>
          <p className="text-sm">
            Rider <b>{c.courierName ?? c.courierId}</b> says <b>{c.customerName ?? c.customerId}</b> didn&apos;t pay the cash fee.
            {c.note ? ` “${c.note}”` : ""}
          </p>
          {c.status === "open" ? (
            <>
              <p className="text-xs text-muted">Customer&apos;s wallet now: {formatRs(c.customerBalance ?? 0)}</p>
              <input
                className="field"
                placeholder="Note (needed to reject)"
                value={notes[c.id] ?? ""}
                onChange={(e) => setNotes({ ...notes, [c.id]: e.target.value })}
              />
              <div className="flex flex-wrap gap-2">
                <Button
                  disabled={!!busy}
                  onClick={() =>
                    void run(c.id, () => approveRiderFeeClaim(c.id, notes[c.id] ?? ""), `${formatRs(c.amount)} moved to the rider.`).then(
                      (r) => r && reload(),
                    )
                  }
                >
                  Approve · move {formatRs(c.amount)} to the rider
                </Button>
                <Button
                  variant="outline"
                  disabled={!!busy || !(notes[c.id] ?? "").trim()}
                  onClick={() =>
                    void run(`r${c.id}`, () => rejectRiderFeeClaim(c.id, notes[c.id] ?? ""), "Report rejected. Nothing moved.").then(
                      (r) => r && reload(),
                    )
                  }
                >
                  Reject
                </Button>
              </div>
            </>
          ) : (
            <p className="text-xs text-muted">
              {c.status === "approved" ? "Fee moved to the rider" : "Rejected, nothing moved"}
              {c.resolvedAt ? ` · ${formatWhen(c.resolvedAt)}` : ""}
              {c.resolveNote ? ` · ${c.resolveNote}` : ""}
            </p>
          )}
        </Card>
      ))}
    </div>
  );
}
