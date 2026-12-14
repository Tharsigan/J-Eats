/** Receipts (lib/receipt.ts, lib/receiptPdf.ts): LKR formatting, the demo receipt rules (never paid before the
 * money is recorded) and a real A4 PDF with the official logo and the stored order details. */
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { test } from "node:test";
import { jsPDF } from "jspdf";
import { buildMockReceipt, formatLKR, receiptFileName, receiptTotals, ReceiptUnavailable, type Receipt } from "../../lib/receipt";
import { buildReceiptPdf, pdfText, receiptNotes } from "../../lib/receiptPdf";
import type { Order } from "../../lib/types";

const LOGO = `data:image/jpeg;base64,${readFileSync(new URL("../../public/images/logo-light.jpeg", import.meta.url)).toString("base64")}`;

function order(over: Partial<Order> = {}): Order {
  return {
    id: "JE-1045",
    customerId: "u_cus",
    customerName: "Mira Sen",
    items: [{ name: "Chicken Kottu", qty: 2, price: 1100 }],
    lines: [{ itemId: "m_kottu", name: "Chicken Kottu", qty: 2, unitPrice: 550, spice: "medium", notes: "", image: "" }],
    total: 1100,
    status: "accepted",
    fulfillment: "pickup",
    payment: "wallet",
    paymentStatus: "paid",
    paymentRef: "PAY-8F3K2Q",
    placedAt: "2026-12-14T03:20:00Z",
    createdAt: "2026-12-14T03:20:00Z",
    vendorName: "Central Canteen",
    ...over,
  } as Order;
}

test("LKR formatting and a meaningful file name", () => {
  assert.equal(formatLKR(1250), "LKR 1,250.00");
  assert.equal(formatLKR(99.5), "LKR 99.50");
  assert.equal(formatLKR(-200), "-LKR 200.00");
  assert.equal(receiptFileName({ orderId: "JE-1045" }), "JEats_Receipt_JE-1045.pdf");
  assert.equal(receiptFileName({ orderId: "JE-1045/../x" }), "JEats_Receipt_JE-1045x.pdf");
});

test("a wallet order gets a payment receipt with the stored amounts and a masked email", () => {
  const r = buildMockReceipt(order(), { name: "Mira Sen", email: "mira.demo@example.edu" }, []);
  assert.equal(r.kind, "payment");
  assert.equal(r.receiptNumber, "RC-1045");
  assert.equal(r.customer.email, "mi•••@example.edu");
  assert.equal(r.subtotal, 1100);
  assert.equal(r.amountPaid, 1100);
  assert.equal(r.payment.statusLabel, "Paid");
  assert.deepEqual(r, buildMockReceipt(order(), { name: "Mira Sen", email: "mira.demo@example.edu" }, []), "same receipt every time");
});

test("COD is never shown as paid before the counter records the payment", () => {
  const cod = order({
    payment: "cash",
    fulfillment: "delivery",
    paymentStatus: "pending",
    paymentRef: "CASH-77AB",
    riderFeeCash: true,
    deliveryFee: 100,
    counterPayment: { status: "awaiting", amount: 1100 },
  });
  const r = buildMockReceipt(cod, { name: "Mira Sen" }, []);
  assert.equal(r.kind, "order");
  assert.equal(r.amountPaid, 0);
  assert.equal(r.paidAt, undefined);
  assert.equal(r.payment.statusLabel, "Awaiting counter payment");
  assert.equal(receiptTotals(r).at(-1)!.label, "Amount due");
  assert.match(receiptNotes(r)[0], /Not paid yet/);
  const paid = buildMockReceipt(
    { ...cod, paymentStatus: "paid", counterPayment: { status: "verified", amount: 1100, receipt: "R-7781", verifiedAt: "2026-12-14T05:00:00Z" } },
    { name: "Mira Sen" },
    [],
  );
  assert.equal(paid.kind, "payment");
  assert.equal(paid.payment.counterReceipt, "R-7781");
  assert.equal(paid.paidAt, "2026-12-14T05:00:00Z");
  assert.equal(paid.receiptNumber, r.receiptNumber);
  // The rider's cash fee is shown, outside the total.
  assert.ok(receiptTotals(paid).some((row) => row.label === "Rider delivery fee" && row.note?.includes("not included")));
});

test("no receipt for an unpaid card order or a cancelled unpaid order", () => {
  assert.throws(() => buildMockReceipt(order({ payment: "card", paymentStatus: "pending" }), { name: "M" }, []), (e: unknown) => e instanceof ReceiptUnavailable && e.code === "payment_pending");
  assert.throws(
    () => buildMockReceipt(order({ payment: "cash", paymentStatus: "pending", status: "cancelled" }), { name: "M" }, []),
    (e: unknown) => e instanceof ReceiptUnavailable && e.code === "not_charged",
  );
});

test("PDF: A4, the official logo embedded, every detail present", () => {
  const r: Receipt = {
    ...buildMockReceipt(order({ discount: 100, promoCode: "FIRSTBITE", total: 1000 }), { name: "Mira Sen", email: "mira.demo@example.edu" }, []),
    payment: { method: "card", methodLabel: "Online payment · PayHere", provider: "payhere", status: "paid", statusLabel: "Paid", reference: "PAY-8F3K2Q", gatewayReference: "320025071278" },
  };
  const doc = buildReceiptPdf(jsPDF, r, LOGO, { compress: false });
  const size = doc.internal.pageSize;
  assert.equal(Math.round(size.getWidth()), 210);
  assert.equal(Math.round(size.getHeight()), 297);
  const bytes = Buffer.from(doc.output("arraybuffer"));
  if (process.env.RECEIPT_PDF_OUT) writeFileSync(process.env.RECEIPT_PDF_OUT, bytes);
  const text = bytes.toString("latin1");
  assert.ok(text.startsWith("%PDF-"));
  assert.match(text, /\/Subtype \/Image/);
  assert.match(text, /\/Filter \/DCTDecode/, "the logo goes in as a JPEG");
  for (const s of ["J-Eats", "PAYMENT RECEIPT", "RC-1045", "JE-1045", "PAY-8F3K2Q", "320025071278", "Mira Sen", "Central Canteen",
    "Chicken Kottu", "LKR 550.00", "LKR 1,100.00", "FIRSTBITE", "-LKR 100.00", "LKR 1,000.00", "Total amount paid", "Online payment", "Thank you"]) {
    assert.ok(text.includes(s), `PDF has ${s}`);
  }
  assert.equal(doc.getNumberOfPages(), 1);
});

test("PDF: a long order flows onto a second page with the footer on both", () => {
  const many = order({
    lines: Array.from({ length: 40 }, (_, i) => ({ itemId: `m${i}`, name: `Item ${i + 1}`, qty: 1, unitPrice: 100, spice: "medium", notes: "", image: "" })) as Order["lines"],
    total: 4000,
  });
  const doc = buildReceiptPdf(jsPDF, buildMockReceipt(many, { name: "Mira Sen" }, []), LOGO, { compress: false });
  assert.ok(doc.getNumberOfPages() >= 2);
  const text = Buffer.from(doc.output("arraybuffer")).toString("latin1");
  assert.ok(text.includes("Page 2 of"));
  assert.ok(text.includes("Item 40"));
});

test("PDF text stays inside the standard fonts", () => {
  assert.equal(pdfText("mi•••@x.lk – ok × 2"), "mi***@x.lk - ok x 2");
  assert.equal(pdfText("Kottu ரொட்டி"), "Kottu ");
});
