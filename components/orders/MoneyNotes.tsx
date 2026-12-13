import { DIRECT_PAY_LEAD_MINUTES, REFUND_SOURCE, cancelPreview } from "@/lib/settlement";
import type { Order } from "@/lib/types";
import { formatRs } from "@/lib/utils";

const when = (iso?: string) =>
  iso ? new Date(iso).toLocaleString("en-GB", { hour: "numeric", minute: "2-digit", day: "numeric", month: "short" }) : "";

/** What cancelling now would do with the customer's money (food only; the rider fee is never part of it). */
export function cancelQuoteText(o: Order): string {
  const q = cancelPreview(o);
  if (q.foodPaid <= 0) return "No charge has been made yet, so nothing is kept.";
  const to = o.payment === "cash" ? "in cash at the cafeteria counter" : o.payment === "wallet" ? "to your wallet" : "to your card";
  const parts = [`You get ${formatRs(q.customerRefund)} back ${to}.`];
  if (q.cafeteriaKept > 0) parts.push(`The cafeteria keeps ${formatRs(q.cafeteriaKept)} (50% of the food) because it already accepted the order.`);
  if (q.riderFee > 0 && q.riderPayer === "customer") parts.push(`${formatRs(q.riderFee)} from your wallet goes to the rider who accepted the delivery.`);
  return parts.join(" ");
}

/** Cash delivery: the food is paid at the cafeteria counter before delivery. */
export function CounterPaymentNote({ order }: { order: Order }) {
  const cp = order.counterPayment;
  if (!cp || order.status === "cancelled") return null;
  if (cp.status === "verified") {
    return (
      <p className="note-ok mt-2 rounded-xl px-3 py-2 text-sm">
        Cash on Delivery · payment verified: food paid at the cafeteria counter{cp.receipt ? ` (receipt ${cp.receipt})` : ""}.
        Pay the rider only the delivery fee.
      </p>
    );
  }
  const minutes = cp.verifyMinutes ?? DIRECT_PAY_LEAD_MINUTES;
  return (
    <p className="note-warn mt-2 rounded-xl px-3 py-2 text-sm">
      Cash on Delivery · pay at the cafeteria counter. Payment: waiting. Pay {formatRs(cp.amount)} for the food at{" "}
      {order.vendorName ?? "the cafeteria"}&apos;s counter{order.vendorLocation ? ` (${order.vendorLocation})` : ""}
      {cp.payBy ? ` by ${when(cp.payBy)}` : ""}. If the cafeteria hasn&apos;t confirmed it {minutes} minutes before your slot, the
      order is cancelled. The kitchen starts preparing only after your payment is confirmed. The rider never takes money for
      the food.
    </p>
  );
}

/** After a cancel: where each refund comes from and whether it is done. */
export function RefundNotes({ order }: { order: Order }) {
  const s = order.settlement;
  if (order.status !== "cancelled" || (!s && !order.refunds?.length)) return null;
  return (
    <div className="mt-2 space-y-1 text-sm">
      {(s?.cafeteriaKept ?? 0) > 0 && (
        <p className="text-muted">The cafeteria kept {formatRs(s!.cafeteriaKept)} (50% of the food) because it had already accepted the order.</p>
      )}
      {order.refunds?.map((r) => (
        <p key={r.id}>
          Refund {formatRs(r.amount)} of your {REFUND_SOURCE[r.source] ?? r.source}:{" "}
          {r.status === "completed"
            ? r.destination === "cash" ? "handed back in cash." : `back in your ${r.destination}.`
            : r.status === "failed"
              ? "the card refund failed; J Eats staff will retry it."
              : r.destination === "cash"
                ? "collect it in cash at the cafeteria counter."
                : "J Eats staff are sending it to your card (it can take a few days)."}
        </p>
      ))}
      {(s?.riderPaid ?? 0) > 0 && s?.riderPayer === "customer" && (
        <p className="text-muted">{formatRs(s.riderPaid)} went from your wallet to the rider who had accepted the delivery.</p>
      )}
    </div>
  );
}
