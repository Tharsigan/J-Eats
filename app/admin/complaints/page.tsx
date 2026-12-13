"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { EmptyState } from "@/components/ui/Panel";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { COMPLAINT_TONE } from "@/components/orders/ComplaintDialog";
import {
  addComplaintMessage,
  getComplaint,
  getComplaintEvidence,
  investigateComplaint,
  listAdminComplaints,
  rejectComplaint,
  resolveComplaint,
  type Complaint,
  type ComplaintFault,
} from "@/lib/api/complaints";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { formatRs, formatWhen } from "@/lib/utils";
import { MessageSquareWarning } from "lucide-react";
import { useState } from "react";

const FAULTS: { id: ComplaintFault; label: string }[] = [
  { id: "cafeteria", label: "Cafeteria" },
  { id: "rider", label: "Rider" },
  { id: "customer", label: "Customer" },
  { id: "none", label: "Nobody" },
];

/** Customers' complaints. A refund needs the cafeteria at fault on a delivered order: wallet credit, from the cafeteria's balance. */
export default function ComplaintsPage() {
  const [all, setAll] = useState(false);
  const { data: rows, error: loadError, reload } = useApi(() => listAdminComplaints(all ? "all" : "active"), [all]);
  const { busy, error, message, run } = useAction();

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Admin / Complaints"
        title="Customers' complaints."
        subtitle="Investigate, reply and close each report. When the cafeteria was at fault on a delivered order you can refund the food to the customer's wallet; it comes off the cafeteria's J Eats balance."
      />
      <div className="flex gap-2">
        <Button size="sm" variant={!all ? "soft" : "outline"} onClick={() => setAll(false)}>
          Open
        </Button>
        <Button size="sm" variant={all ? "soft" : "outline"} onClick={() => setAll(true)}>
          All
        </Button>
      </div>
      {(error || loadError) && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error || loadError}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      {rows?.length === 0 && (
        <div className="panel">
          <EmptyState icon={MessageSquareWarning} title="No complaints here">
            Problems customers report from their orders show up here.
          </EmptyState>
        </div>
      )}
      {(rows ?? []).map((c) => (
        <ComplaintCard key={c.id} c={c} busy={busy} run={run} onDone={() => void reload()} />
      ))}
    </div>
  );
}

function ComplaintCard({ c, busy, run, onDone }: { c: Complaint; busy: string | null; run: ReturnType<typeof useAction>["run"]; onDone: () => void }) {
  const [detail, setDetail] = useState<Complaint | null>(null);
  const [reply, setReply] = useState("");
  const [internal, setInternal] = useState(false);
  const [response, setResponse] = useState("");
  const [fault, setFault] = useState<ComplaintFault>("none");
  const [amount, setAmount] = useState("");
  const open = c.status === "open" || c.status === "investigating";
  const full = detail ?? c;
  const refund = amount.trim() ? Number(amount) : 0;
  const done = (r: unknown) => {
    if (r) {
      onDone();
      void getComplaint(c.id).then(setDetail).catch(() => {});
    }
  };

  async function viewEvidence(id: number) {
    const blob = await getComplaintEvidence(c.id, id);
    window.open(URL.createObjectURL(blob), "_blank", "noopener");
  }

  return (
    <Card className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold">
          {c.orderId} · {c.categoryLabel}{" "}
          <Badge tone={COMPLAINT_TONE[c.status]} className="capitalize">
            {c.status}
          </Badge>
        </p>
        <p className="text-xs text-muted">{formatWhen(c.createdAt)}</p>
      </div>
      <p className="text-sm">
        <b>{c.customerName}</b> about {c.vendorName}: “{c.description}”
        {c.requestedAmount ? ` Asks for ${formatRs(c.requestedAmount)}.` : ""}
      </p>
      {!open && (
        <p className="text-sm text-muted">
          {c.response}
          {c.refundAmount ? ` · ${formatRs(c.refundAmount)} refunded` : ""}
          {c.fault ? ` · fault: ${c.fault}` : ""}
        </p>
      )}
      {!detail ? (
        <Button size="sm" variant="outline" onClick={() => void getComplaint(c.id).then(setDetail)}>
          Show history
        </Button>
      ) : (
        <ol className="space-y-1.5 text-sm">
          {(full.events ?? []).map((e, i) => (
            <li key={i} className="rounded-xl border border-border px-3 py-1.5">
              <span className="block text-xs text-muted">
                {e.by} · {formatWhen(e.at)}
                {e.status ? ` · ${e.status}` : ""}
                {e.internal ? " · internal note" : ""}
              </span>
              {e.body}
            </li>
          ))}
          {(full.evidence ?? []).map((e) => (
            <li key={e.id}>
              <button type="button" className="text-sm font-semibold text-brand hover:underline" onClick={() => void viewEvidence(e.id)}>
                View {e.name}
              </button>
            </li>
          ))}
        </ol>
      )}
      {open && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <input className="field min-w-0 flex-1" maxLength={2000} placeholder="Message to the customer" value={reply} onChange={(e) => setReply(e.target.value)} aria-label="Message" />
            <label className="flex items-center gap-1.5 text-xs text-muted">
              <input type="checkbox" checked={internal} onChange={(e) => setInternal(e.target.checked)} /> Internal note
            </label>
            <Button size="sm" disabled={busy === `m${c.id}` || !reply.trim()} onClick={() => void run(`m${c.id}`, () => addComplaintMessage(c.id, reply.trim(), internal), "Sent.").then((r) => { if (r) setReply(""); done(r); })}>
              Send
            </Button>
            {c.status === "open" && (
              <Button size="sm" variant="outline" disabled={busy === `i${c.id}`} onClick={() => void run(`i${c.id}`, () => investigateComplaint(c.id), "Marked as investigating.").then(done)}>
                Investigating
              </Button>
            )}
          </div>
          <div className="space-y-2 rounded-xl border border-border p-3">
            <p className="text-sm font-semibold">Close it</p>
            <div className="flex flex-wrap gap-2">
              <span className="self-center text-xs text-muted">At fault:</span>
              {FAULTS.map((f) => (
                <Button key={f.id} type="button" size="sm" variant={fault === f.id ? "primary" : "outline"} onClick={() => setFault(f.id)}>
                  {f.label}
                </Button>
              ))}
            </div>
            {fault === "cafeteria" && (
              <label className="block text-sm">
                Refund to the customer&apos;s wallet{full.refundable !== undefined ? ` (up to ${formatRs(full.refundable)})` : ""}
                <input className="field mt-1" inputMode="decimal" placeholder="0 for none" value={amount} onChange={(e) => setAmount(e.target.value)} />
              </label>
            )}
            <textarea className="field min-h-16" maxLength={2000} placeholder="Reply the customer sees (required)" value={response} onChange={(e) => setResponse(e.target.value)} aria-label="Reply to the customer" />
            <div className="flex flex-wrap gap-2">
              <Button
                size="sm"
                disabled={busy === `s${c.id}` || response.trim().length < 5 || Number.isNaN(refund)}
                onClick={() => void run(`s${c.id}`, () => resolveComplaint(c.id, response.trim(), fault, fault === "cafeteria" ? refund : 0), refund > 0 && fault === "cafeteria" ? `${c.orderId}: resolved, ${formatRs(refund)} refunded.` : `${c.orderId}: resolved.`).then(done)}
              >
                Resolve
              </Button>
              <Button size="sm" variant="danger" disabled={busy === `x${c.id}` || response.trim().length < 5} onClick={() => void run(`x${c.id}`, () => rejectComplaint(c.id, response.trim()), `${c.orderId}: rejected.`).then(done)}>
                Reject
              </Button>
            </div>
          </div>
        </div>
      )}
    </Card>
  );
}
