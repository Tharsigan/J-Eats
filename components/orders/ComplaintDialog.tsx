"use client";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import {
  COMPLAINT_CATEGORIES,
  addComplaintEvidence,
  addComplaintMessage,
  getComplaint,
  openComplaint,
  type Complaint,
  type ComplaintCategory,
} from "@/lib/api/complaints";
import type { Order } from "@/lib/types";
import { formatRs, formatWhen } from "@/lib/utils";
import { MessageSquareWarning } from "lucide-react";
import { useEffect, useId, useState } from "react";

export const COMPLAINT_TONE = { open: "warn", investigating: "info", resolved: "soft", rejected: "muted" } as const;

/**
 * Report a problem with an order to J Eats support, or follow an existing report
 * (same look as the cancel dialog). Refunds are decided by support, never automatically.
 */
export function ComplaintDialog({
  order,
  existing,
  onClose,
  onChanged,
}: {
  order: Order;
  existing?: Complaint;
  onClose: () => void;
  onChanged?: () => void;
}) {
  const titleId = useId();
  const [complaint, setComplaint] = useState<Complaint | undefined>(existing);
  const [category, setCategory] = useState<ComplaintCategory | "">("");
  const [text, setText] = useState("");
  const [amount, setAmount] = useState("");
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (existing) getComplaint(existing.id).then(setComplaint).catch(() => {});
  }, [existing]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  async function act(fn: () => Promise<Complaint>) {
    setBusy(true);
    setError("");
    try {
      setComplaint(await fn());
      onChanged?.();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong. Try again.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  const open = complaint && (complaint.status === "open" || complaint.status === "investigating");
  const asked = amount.trim() ? Number(amount) : undefined;
  const ready = category && text.trim().length >= 10 && (asked === undefined || (asked > 0 && asked <= order.total));

  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center p-3 sm:items-center" role="dialog" aria-modal="true" aria-labelledby={titleId}>
      <button type="button" aria-label="Close" className="absolute inset-0 bg-[#07101f]/50" onClick={() => !busy && onClose()} />
      <div className="rise-in relative max-h-[90vh] w-full max-w-md overflow-y-auto rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-raised)]">
        <span className="grid h-10 w-10 place-items-center rounded-full bg-warn-soft text-warn">
          <MessageSquareWarning aria-hidden className="h-5 w-5" />
        </span>
        <h2 id={titleId} className="mt-3 font-display text-lg font-bold">
          {complaint ? `Your report on ${order.id}` : `Report a problem with ${order.id}`}
        </h2>
        <p className="mt-1 text-sm text-muted">
          {order.vendorName} · {order.items.map((i) => `${i.qty}× ${i.name}`).join(", ")} · {formatRs(order.total)}
        </p>

        {complaint ? (
          <>
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <Badge tone={COMPLAINT_TONE[complaint.status]} dot className="capitalize">
                {complaint.status}
              </Badge>
              <span className="text-sm font-semibold">{complaint.categoryLabel}</span>
            </div>
            {complaint.refundAmount ? (
              <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{formatRs(complaint.refundAmount)} was refunded to your J Eats wallet.</p>
            ) : null}
            <ol className="mt-4 space-y-2 text-sm">
              {(complaint.events ?? []).map((e, i) => (
                <li key={i} className="rounded-xl border border-border px-3 py-2">
                  <span className="block text-xs text-muted">
                    {e.by === "customer" ? "You" : "J Eats support"} · {formatWhen(e.at)}
                    {e.kind === "status" && e.status ? ` · ${e.status}` : ""}
                  </span>
                  {e.kind === "evidence" ? `Attached ${e.body}` : e.body}
                </li>
              ))}
            </ol>
            {open && (
              <div className="mt-4 space-y-2">
                <textarea className="field min-h-16" maxLength={2000} placeholder="Add a message for J Eats support" value={reply} onChange={(e) => setReply(e.target.value)} aria-label="Message" />
                <div className="flex flex-wrap items-center gap-2">
                  <Button size="sm" disabled={busy || !reply.trim()} onClick={() => void act(() => addComplaintMessage(complaint.id, reply.trim())).then((ok) => ok && setReply(""))}>
                    Send
                  </Button>
                  {(complaint.evidence?.length ?? 0) < 3 && (
                    <label className="cursor-pointer text-sm font-semibold text-brand hover:underline">
                      Attach a photo
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp,application/pdf"
                        className="sr-only"
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) void act(() => addComplaintEvidence(complaint.id, f));
                          e.target.value = "";
                        }}
                      />
                    </label>
                  )}
                </div>
              </div>
            )}
          </>
        ) : (
          <>
            <fieldset className="mt-4">
              <legend className="text-sm font-semibold">What went wrong?</legend>
              <div className="mt-2 flex flex-wrap gap-2">
                {COMPLAINT_CATEGORIES.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    aria-pressed={category === c.id}
                    onClick={() => setCategory(c.id)}
                    className={`rounded-full border px-3 py-1.5 text-sm transition ${
                      category === c.id ? "border-warn bg-warn-soft font-semibold text-warn" : "border-border-strong hover:bg-surface-2"
                    }`}
                  >
                    {c.label}
                  </button>
                ))}
              </div>
            </fieldset>
            <textarea className="field mt-3 min-h-24" maxLength={2000} placeholder="Tell us what happened (at least 10 characters)" value={text} onChange={(e) => setText(e.target.value)} aria-label="What happened" />
            <label className="mt-3 block text-sm font-semibold">
              Refund you are asking for <span className="font-normal text-muted">(optional, up to {formatRs(order.total)})</span>
              <input className="field mt-1" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="e.g. 250" />
            </label>
            <p className="note-warn mt-3 rounded-xl px-3 py-2 text-sm">J Eats support reviews every report. If the cafeteria was at fault, support can refund the food to your J Eats wallet.</p>
          </>
        )}

        {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
        <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button variant="outline" onClick={onClose} disabled={busy}>
            Close
          </Button>
          {!complaint && (
            <Button disabled={busy || !ready} onClick={() => void act(() => openComplaint(order.id, { category: category as ComplaintCategory, description: text.trim(), requestedAmount: asked }))}>
              {busy ? "Sending…" : "Send report"}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
