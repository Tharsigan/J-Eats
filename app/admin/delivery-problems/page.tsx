"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { EmptyState } from "@/components/ui/Panel";
import { TriangleAlert } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { adminCancelOrder, getDeliveryProblems, retryDelivery } from "@/lib/api/admin";
import { PROBLEM_REASONS } from "@/lib/api/courier";
import { useAction, useApi } from "@/lib/hooks/useApi";
import type { DeliveryProblem } from "@/lib/types";
import { formatWhen } from "@/lib/utils";
import { useState } from "react";

type Fault = "customer" | "cafeteria" | "system";

const FAULTS: { id: Fault; label: string; hint: string }[] = [
  { id: "customer", label: "Customer's fault", hint: "The cafeteria keeps 50% of the food; the rider's fee comes from the customer's wallet." },
  { id: "cafeteria", label: "Cafeteria's fault", hint: "Full refund; the cafeteria pays the rider's fee." },
  { id: "system", label: "Nobody's fault", hint: "Full refund; nobody pays the rider." },
];

/** Riders' reports that a delivery can't be completed. Reporting moves no money: support answers here. */
export default function DeliveryProblemsPage() {
  const [all, setAll] = useState(false);
  const { data: rows, error: loadError, reload } = useApi(() => getDeliveryProblems(all ? "all" : "open"), [all]);
  const { busy, error, message, run } = useAction();

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Admin / Delivery problems"
        title="Riders who can't complete a delivery."
        subtitle="Reach the customer, then tell the rider to try again, or cancel the order. A cancel follows the usual rules for who caused it; reporting itself charges nobody."
      />
      <div className="flex gap-2">
        <Button size="sm" variant={!all ? "soft" : "outline"} onClick={() => setAll(false)}>
          Waiting
        </Button>
        <Button size="sm" variant={all ? "soft" : "outline"} onClick={() => setAll(true)}>
          All
        </Button>
      </div>
      {(error || loadError) && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error || loadError}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      {rows?.length === 0 && <div className="panel"><EmptyState icon={TriangleAlert} title="No reports here">Problems riders report from an active delivery show up here.</EmptyState></div>}
      {(rows ?? []).map((p) => (
        <ProblemCard key={p.id} p={p} busy={busy} run={run} onDone={() => void reload()} />
      ))}
    </div>
  );
}

function ProblemCard({ p, busy, run, onDone }: { p: DeliveryProblem; busy: string | null; run: ReturnType<typeof useAction>["run"]; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [reason, setReason] = useState(`Rider could not deliver: ${PROBLEM_REASONS[p.reason]}`);
  const [fault, setFault] = useState<Fault>("customer");
  const done = (r: unknown) => {
    if (r) onDone();
  };
  return (
    <Card className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold">
          {p.orderId} <Badge tone={p.status === "open" ? "warn" : "muted"}>{p.status}</Badge>
        </p>
        <p className="text-xs text-muted">{formatWhen(p.createdAt)}</p>
      </div>
      <p className="text-sm">
        Rider <b>{p.courierName ?? p.courierId}</b> reports {PROBLEM_REASONS[p.reason]}
        {p.note ? `: “${p.note}”` : "."} Customer {p.customerName ?? "—"} at {p.destination ?? "—"}.
      </p>
      {p.status !== "open" ? (
        <p className="text-sm text-muted">{p.resolveNote}</p>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <input
              className="field min-w-0 flex-1"
              maxLength={200}
              placeholder="Message to the rider, e.g. Customer is coming down, wait 5 minutes"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              aria-label="Message to the rider"
            />
            <Button size="sm" disabled={busy === `r${p.id}` || !note.trim()} onClick={() => void run(`r${p.id}`, () => retryDelivery(p.id, note), "The rider was told to try again.").then(done)}>
              Tell rider to retry
            </Button>
          </div>
          <div className="space-y-2 rounded-xl border border-border p-3">
            <p className="text-sm font-semibold">Or cancel the order</p>
            <div className="flex flex-wrap gap-2">
              {FAULTS.map((f) => (
                <Button key={f.id} type="button" size="sm" variant={fault === f.id ? "primary" : "outline"} onClick={() => setFault(f.id)}>
                  {f.label}
                </Button>
              ))}
            </div>
            <p className="text-xs text-muted">{FAULTS.find((f) => f.id === fault)?.hint}</p>
            <div className="flex flex-wrap gap-2">
              <input className="field min-w-0 flex-1" maxLength={200} value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Cancel reason" />
              <Button
                size="sm"
                variant="danger"
                disabled={busy === `c${p.id}` || !reason.trim()}
                onClick={() => void run(`c${p.id}`, () => adminCancelOrder(p.orderId, reason, fault), `${p.orderId} cancelled.`).then(done)}
              >
                Cancel order
              </Button>
            </div>
          </div>
        </div>
      )}
    </Card>
  );
}
