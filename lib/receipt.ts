/**
 * Customer receipts: the shape the API sends (GET /orders/<id>/receipt-data, backend/receipts.py),
 * LKR / date formatting shared by the receipt page, the printout and the PDF, and the browser-demo
 * builder that applies the same rules to the mock database.
 *
 * The receipt page, the PDF and the printout all render one Receipt object, fetched from the API by
 * order id, so they always agree. Nothing on a receipt is taken from the page or the URL.
 */
import type { Order } from "./types";

export type ReceiptKind = "payment" | "order";

export type Receipt = {
  receiptNumber: string;
  /** payment: money received and recorded. order: a cash order whose payment is still due. */
  kind: ReceiptKind;
  orderId: string;
  orderStatus: string;
  placedAt: string;
  /** When the payment was recorded: wallet debit, gateway confirmation, counter verification or pickup. */
  paidAt?: string;
  currency: "LKR";
  customer: { name: string; email?: string };
  cafeteria: { name: string; location?: string };
  fulfillment: "pickup" | "delivery";
  destination?: string;
  slot?: string;
  scheduledFor?: string;
  items: { name: string; qty: number; unitPrice: number; amount: number }[];
  subtotal: number;
  deliveryFee?: number;
  /** false: the rider's fee is paid to the rider in cash at the door, outside this total. */
  deliveryFeeInTotal: boolean;
  discount?: number;
  promoCode?: string;
  total: number;
  amountPaid: number;
  payment: {
    method: "wallet" | "card" | "cash";
    methodLabel: string;
    provider: string;
    status: string;
    statusLabel: string;
    reference?: string;
    /** The gateway's own payment id (PayHere payment_id), once it has confirmed the payment. */
    gatewayReference?: string;
    /** The cafeteria's counter receipt number for a cash payment it verified. */
    counterReceipt?: string;
    /** A test (simulated) payment: no money moved. */
    test?: boolean;
    /** One payment that covered several orders (one per cafeteria). */
    shared?: { amount: number; orders: string[] };
  };
  refunds?: { amount: number; destination: string; status: string; at?: string }[];
};

/** Why there is no receipt yet: the API's 409 code. */
export type ReceiptUnavailableCode = "payment_pending" | "payment_failed" | "not_charged";

const LKR = new Intl.NumberFormat("en-LK", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** LKR 1,250.00 */
export function formatLKR(amount: number): string {
  const sign = amount < 0 ? "-" : "";
  return `${sign}LKR ${LKR.format(Math.abs(amount))}`;
}

/** 14 Dec 2026, 09:05 (campus time, the same wherever the receipt is opened). */
export function formatReceiptDate(iso?: string): string {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "-";
  return d.toLocaleString("en-GB", {
    timeZone: "Asia/Colombo",
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

/** JEats_Receipt_JE-1045.pdf */
export function receiptFileName(r: Pick<Receipt, "orderId">): string {
  return `JEats_Receipt_${r.orderId.replace(/[^A-Za-z0-9-]/g, "")}.pdf`;
}

export function receiptTitle(r: Pick<Receipt, "kind">): string {
  return r.kind === "payment" ? "Payment Receipt" : "Order Receipt";
}

export function receiptNumberFor(orderId: string): string {
  return `RC-${orderId.startsWith("JE-") ? orderId.slice(3) : orderId}`;
}

export function maskEmail(email?: string): string | undefined {
  if (!email || !email.includes("@")) return undefined;
  const [local, domain] = email.split("@");
  return `${local.slice(0, 2)}•••@${domain}`;
}

/** Rows of the money summary, in order, for the page, the printout and the PDF. */
export function receiptTotals(r: Receipt): { label: string; value: string; strong?: boolean; note?: string }[] {
  const rows: { label: string; value: string; strong?: boolean; note?: string }[] = [
    { label: "Subtotal", value: formatLKR(r.subtotal) },
  ];
  if (r.deliveryFee) {
    rows.push(
      r.deliveryFeeInTotal
        ? { label: "Delivery fee", value: formatLKR(r.deliveryFee) }
        : { label: "Rider delivery fee", value: formatLKR(r.deliveryFee), note: "Paid to the rider in cash · not included in the total" },
    );
  }
  if (r.discount) rows.push({ label: `Discount${r.promoCode ? ` (${r.promoCode})` : ""}`, value: formatLKR(-r.discount) });
  rows.push({ label: "Order total", value: formatLKR(r.total) });
  rows.push({ label: r.kind === "payment" ? "Total amount paid" : "Amount due", value: formatLKR(r.kind === "payment" ? r.amountPaid : r.total), strong: true });
  return rows;
}

const PAID = ["paid", "refunded", "part_refunded", "refund_pending"];
const STATUS_LABELS: Record<string, string> = {
  paid: "Paid",
  refunded: "Refunded",
  part_refunded: "Partly refunded",
  refund_pending: "Paid · refund pending",
};

export class ReceiptUnavailable extends Error {
  constructor(
    public code: ReceiptUnavailableCode,
    message: string,
  ) {
    super(message);
  }
}

/**
 * The browser demo's receipt for one mock order: the same rules as backend/receipts.py. The caller
 * has already checked that the order belongs to the signed-in customer.
 */
export function buildMockReceipt(order: Order, customer: { name: string; email?: string }, siblings: Order[]): Receipt {
  const status = order.paymentStatus ?? "pending";
  const cp = order.counterPayment;
  let kind: ReceiptKind = "payment";
  let paidAt: string | undefined;
  if (order.payment === "card" || order.payment === "wallet") {
    if (!PAID.includes(status)) {
      throw new ReceiptUnavailable(
        order.status === "cancelled" ? "not_charged" : "payment_pending",
        order.status === "cancelled" ? "This order was cancelled before it was paid. Nothing was charged." : "We're still waiting for the payment to be confirmed.",
      );
    }
    paidAt = order.createdAt ?? order.placedAt;
  } else if (cp?.status === "verified") {
    paidAt = cp.verifiedAt;
  } else if (!cp && PAID.includes(status)) {
    paidAt = order.timeline?.filter((t) => t.status === "delivered").at(-1)?.at ?? order.createdAt ?? order.placedAt;
  } else if (order.status === "cancelled") {
    throw new ReceiptUnavailable("not_charged", "This order was cancelled before it was paid. Nothing was charged.");
  } else {
    kind = "order";
  }
  const items = (order.lines ?? []).length
    ? (order.lines ?? []).map((l) => ({ name: l.name, qty: l.qty, unitPrice: l.unitPrice, amount: l.unitPrice * l.qty }))
    : order.items.map((i) => ({ name: i.name, qty: i.qty, unitPrice: i.qty ? i.price / i.qty : i.price, amount: i.price }));
  const subtotal = items.reduce((s, i) => s + i.amount, 0);
  const shared = order.paymentRef ? siblings.filter((o) => o.paymentRef === order.paymentRef) : [];
  const statusLabel =
    kind === "order" ? (order.fulfillment === "delivery" ? "Awaiting counter payment" : "Payment due on pickup") : status === "pending" ? "Paid" : STATUS_LABELS[status] ?? "Paid";
  return {
    receiptNumber: receiptNumberFor(order.id),
    kind,
    orderId: order.id,
    orderStatus: order.status,
    placedAt: order.createdAt ?? order.placedAt,
    paidAt,
    currency: "LKR",
    customer: { name: customer.name || order.customerName, email: maskEmail(customer.email) },
    cafeteria: { name: order.vendorName ?? "Campus cafeteria", location: order.vendorLocation },
    fulfillment: order.fulfillment,
    destination: order.fulfillment === "delivery" ? order.destination : undefined,
    slot: order.slot,
    scheduledFor: order.scheduledFor,
    items,
    subtotal,
    deliveryFee: order.deliveryFee || undefined,
    deliveryFeeInTotal: !order.riderFeeCash,
    discount: order.discount || undefined,
    promoCode: order.discount ? order.promoCode : undefined,
    total: order.total,
    amountPaid: kind === "payment" ? order.total : 0,
    payment: {
      method: order.payment,
      methodLabel:
        order.payment === "wallet"
          ? "J-Eats wallet"
          : order.payment === "card"
            ? "Card · demo payment (no money charged)"
            : order.fulfillment === "delivery"
              ? "Cash on delivery · paid at the cafeteria counter"
              : "Cash · paid at the cafeteria on pickup",
      provider: order.payment === "card" ? "simulated" : order.payment,
      status: kind === "payment" ? status : "pending",
      statusLabel,
      reference: order.paymentRef,
      counterReceipt: cp?.status === "verified" ? cp.receipt : undefined,
      test: order.payment === "card",
      shared: shared.length > 1 ? { amount: shared.reduce((s, o) => s + o.total, 0), orders: shared.map((o) => o.id).sort() } : undefined,
    },
    refunds: order.refunds?.length
      ? order.refunds.map((f) => ({ amount: f.amount, destination: f.destination, status: f.status, at: f.resolvedAt ?? f.createdAt }))
      : undefined,
  };
}
