"use client";

import { Button } from "@/components/ui/Button";
import { cancelQuoteText } from "@/components/orders/MoneyNotes";
import { adminCancelOrder } from "@/lib/api/admin";
import { rejectOrder } from "@/lib/api/cafeteria";
import { cancelOrder } from "@/lib/api/orders";
import { CANCEL_REASONS, cancelReason, reasonRequired } from "@/lib/cancel";
import type { CancelRole, Order } from "@/lib/types";
import { formatRs } from "@/lib/utils";
import { CircleX } from "lucide-react";
import { useEffect, useId, useState } from "react";

type Fault = "customer" | "cafeteria" | "system";

export const FAULTS: { id: Fault; label: string; hint: string }[] = [
  { id: "customer", label: "Customer's fault", hint: "The cafeteria keeps 50% of the food once it accepted; the rider's fee comes from the customer's wallet." },
  { id: "cafeteria", label: "Cafeteria's fault", hint: "Full refund; the cafeteria pays the rider's fee." },
  { id: "system", label: "Nobody's fault", hint: "Full refund; nobody pays the rider." },
];

const OTHER = "Other";

/** What the cancel does with the money, in words for whoever is cancelling. */
function moneyText(order: Order, role: CancelRole, fault: Fault): string {
  if (role === "customer") return cancelQuoteText(order);
  const paid = order.paymentStatus === "paid" ? order.total : 0;
  if (role === "cafeteria") {
    return paid > 0
      ? `The customer gets the full ${formatRs(paid)} back and sees your reason.`
      : "Nothing has been charged yet. The customer sees your reason.";
  }
  return FAULTS.find((f) => f.id === fault)!.hint;
}

/**
 * One cancel dialog for everyone who may cancel: the customer (reason optional, refund preview),
 * the cafeteria (reason required, shown to the customer) and J Eats support (reason and who caused it).
 */
export function CancelOrderDialog({
  order,
  role,
  onClose,
  onCancelled,
}: {
  order: Order;
  role: CancelRole;
  onClose: () => void;
  onCancelled?: (o: Order) => void;
}) {
  const titleId = useId();
  const presets = CANCEL_REASONS[role];
  const [choice, setChoice] = useState<string>("");
  const [other, setOther] = useState("");
  const [fault, setFault] = useState<Fault>("system");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const required = reasonRequired(role);
  const typed = choice === OTHER ? other : choice;
  const check = cancelReason(role, typed);
  const ready = !("error" in check) && !(choice === OTHER && required && other.trim().length < 3);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  async function submit() {
    if ("error" in check) return setError(check.error);
    setBusy(true);
    setError("");
    try {
      const done =
        role === "customer"
          ? await cancelOrder(order.id, check.reason)
          : role === "cafeteria"
            ? await rejectOrder(order.id, check.reason)
            : await adminCancelOrder(order.id, check.reason, fault);
      onCancelled?.(done);
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "The order could not be cancelled.");
    } finally {
      setBusy(false);
    }
  }

  const noun = order.preOrder ? "pre-order" : "order";
  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center p-3 sm:items-center" role="dialog" aria-modal="true" aria-labelledby={titleId}>
      <button type="button" aria-label="Close" className="absolute inset-0 bg-[#07101f]/50" onClick={() => !busy && onClose()} />
      <div className="rise-in relative max-h-[90vh] w-full max-w-md overflow-y-auto rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-raised)]">
        <span className="grid h-10 w-10 place-items-center rounded-full bg-danger-soft text-danger">
          <CircleX aria-hidden className="h-5 w-5" />
        </span>
        <h2 id={titleId} className="mt-3 font-display text-lg font-bold">
          Cancel {noun} {order.id}?
        </h2>
        <p className="mt-1 text-sm text-muted">
          {role === "customer" ? order.vendorName : order.customerName} · {order.items.map((i) => `${i.qty}× ${i.name}`).join(", ")} · {formatRs(order.total)}
        </p>

        {role === "admin" && (
          <fieldset className="mt-4">
            <legend className="text-sm font-semibold">Who caused it?</legend>
            <div className="mt-2 flex flex-wrap gap-2">
              {FAULTS.map((f) => (
                <Button key={f.id} type="button" size="sm" variant={fault === f.id ? "primary" : "outline"} aria-pressed={fault === f.id} onClick={() => setFault(f.id)}>
                  {f.label}
                </Button>
              ))}
            </div>
          </fieldset>
        )}

        <fieldset className="mt-4">
          <legend className="text-sm font-semibold">
            Reason {required ? <span className="text-danger">(required{role === "cafeteria" ? ", the customer sees it" : ""})</span> : <span className="font-normal text-muted">(optional)</span>}
          </legend>
          <div className="mt-2 flex flex-wrap gap-2">
            {[...presets, OTHER].map((r) => (
              <button
                key={r}
                type="button"
                aria-pressed={choice === r}
                onClick={() => setChoice(choice === r ? "" : r)}
                className={`rounded-full border px-3 py-1.5 text-sm transition ${
                  choice === r ? "border-danger bg-danger-soft font-semibold text-danger" : "border-border-strong hover:bg-surface-2"
                }`}
              >
                {r}
              </button>
            ))}
          </div>
          {choice === OTHER && (
            <textarea
              autoFocus
              className="field mt-2 min-h-20"
              maxLength={200}
              placeholder={role === "cafeteria" ? "Tell the customer why, e.g. The kottu machine broke down" : "Write the reason"}
              value={other}
              onChange={(e) => setOther(e.target.value)}
              aria-label="Cancellation reason"
            />
          )}
        </fieldset>

        <p className="note-warn mt-4 rounded-xl px-3 py-2 text-sm">{moneyText(order, role, fault)}</p>
        {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}

        <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button variant="outline" onClick={onClose} disabled={busy}>
            Keep {noun}
          </Button>
          <Button variant="danger" onClick={() => void submit()} disabled={busy || !ready}>
            {busy ? "Cancelling…" : `Cancel ${noun}`}
          </Button>
        </div>
      </div>
    </div>
  );
}
