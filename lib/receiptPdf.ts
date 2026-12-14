/**
 * The receipt as an A4 PDF, drawn with jsPDF from the same Receipt object the page shows (so the
 * download and the printout always agree). jsPDF loads only when someone downloads a receipt.
 *
 * buildReceiptPdf() is pure (no DOM) so the test suite can render a real PDF in Node and read it back.
 */
import type { jsPDF as JsPDF } from "jspdf";
import { formatLKR, formatReceiptDate, receiptFileName, receiptTitle, receiptTotals, type Receipt } from "./receipt";

/** The official logo, served from public/images (the same file as images/logo-light.jpeg). */
export const RECEIPT_LOGO_SRC = "/images/logo-light.jpeg";

const NAVY: [number, number, number] = [13, 31, 69];
const BLUE: [number, number, number] = [29, 78, 216];
const GREEN: [number, number, number] = [23, 135, 58];
const MUTED: [number, number, number] = [92, 102, 122];
const LINE: [number, number, number] = [222, 227, 235];
const SOFT: [number, number, number] = [244, 247, 251];
const AMBER: [number, number, number] = [180, 105, 0];

const PAGE_W = 210;
const PAGE_H = 297;
const M = 16; // page margin, mm

/** The standard PDF fonts cover Latin-1 only: map the few other characters we use, drop the rest. */
export function pdfText(s: string): string {
  return s
    .replace(/[•·]/g, (c) => (c === "•" ? "*" : "·"))
    .replace(/[–—]/g, "-")
    .replace(/[‘’]/g, "'")
    .replace(/[“”]/g, '"')
    .replace(/×/g, "x")
    .replace(/[^\x20-\x7E\xA0-\xFF]/g, "");
}

function statusColour(r: Receipt): [number, number, number] {
  if (r.kind === "order") return AMBER;
  return r.payment.status === "paid" || r.payment.status === "pending" ? GREEN : BLUE;
}

/** Notes printed under the payment box, in plain words. */
export function receiptNotes(r: Receipt): string[] {
  const notes: string[] = [];
  if (r.kind === "order") {
    notes.push(
      r.fulfillment === "delivery"
        ? `Not paid yet. Pay ${formatLKR(r.total)} at the ${r.cafeteria.name} counter before your delivery slot. This is an order receipt, not proof of payment.`
        : `Not paid yet. Pay ${formatLKR(r.total)} in cash when you collect your order. This is an order receipt, not proof of payment.`,
    );
  }
  if (r.payment.test) notes.push("Test payment: no real money was charged for this order.");
  if (r.payment.shared) {
    notes.push(`This payment of ${formatLKR(r.payment.shared.amount)} (ref ${r.payment.reference}) covered orders ${r.payment.shared.orders.join(", ")}. This receipt shows ${r.orderId} only.`);
  }
  for (const f of r.refunds ?? []) {
    notes.push(`Refund ${formatLKR(f.amount)} to your ${f.destination}: ${f.status}${f.at ? ` (${formatReceiptDate(f.at)})` : ""}.`);
  }
  return notes;
}

/** Label/value pairs of the "Receipt details" block. */
export function receiptDetails(r: Receipt): [string, string][] {
  const rows: [string, string][] = [
    ["Receipt number", r.receiptNumber],
    ["Order ID", r.orderId],
    ["Order placed", formatReceiptDate(r.placedAt)],
  ];
  if (r.kind === "payment") rows.push(["Payment date", formatReceiptDate(r.paidAt)]);
  rows.push(["Payment reference", r.payment.reference ?? "-"]);
  if (r.payment.gatewayReference) rows.push(["PayHere payment ID", r.payment.gatewayReference]);
  if (r.payment.counterReceipt) rows.push(["Counter receipt", r.payment.counterReceipt]);
  return rows;
}

export function receiptFulfilment(r: Receipt): string {
  const when = [r.scheduledFor ? formatReceiptDate(r.scheduledFor).slice(0, 11) : "", r.slot ?? ""].filter(Boolean).join(", ");
  const base = r.fulfillment === "delivery" ? `Delivery${r.destination ? ` to ${r.destination}` : ""}` : "Pickup at the counter";
  return when ? `${base} · ${when}` : base;
}

export function buildReceiptPdf(JsPDFCtor: typeof JsPDF, r: Receipt, logoDataUrl: string, opts: { compress?: boolean } = {}): JsPDF {
  const doc = new JsPDFCtor({ unit: "mm", format: "a4", orientation: "portrait", compress: opts.compress ?? true });
  doc.setProperties({
    title: `J-Eats ${receiptTitle(r)} ${r.receiptNumber}`,
    subject: `Order ${r.orderId}`,
    author: "J-Eats",
    creator: "J-Eats",
  });
  const t = (s: string) => pdfText(s);
  const right = PAGE_W - M;
  let y = M;

  // ---- header: logo, name, heading
  doc.addImage(logoDataUrl, "JPEG", M, y, 26, 26, "jeats-logo", "FAST");
  doc.setFont("helvetica", "bold");
  doc.setTextColor(...NAVY);
  doc.setFontSize(22);
  doc.text("J-Eats", M + 31, y + 11);
  doc.setFont("helvetica", "normal");
  doc.setFontSize(9);
  doc.setTextColor(...MUTED);
  doc.text("Japura Eats · Campus food ordering", M + 31, y + 17);
  doc.text("University of Sri Jayewardenepura", M + 31, y + 21.5);

  doc.setFont("helvetica", "bold");
  doc.setFontSize(18);
  doc.setTextColor(...NAVY);
  doc.text(t(receiptTitle(r).toUpperCase()), right, y + 9, { align: "right" });
  doc.setFont("helvetica", "normal");
  doc.setFontSize(10);
  doc.setTextColor(...MUTED);
  doc.text(t(`No. ${r.receiptNumber}`), right, y + 15, { align: "right" });
  // status pill
  const pill = t(r.payment.statusLabel.toUpperCase());
  doc.setFont("helvetica", "bold");
  doc.setFontSize(8.5);
  const pw = doc.getTextWidth(pill) + 8;
  doc.setFillColor(...statusColour(r));
  doc.roundedRect(right - pw, y + 18.5, pw, 6.5, 3.2, 3.2, "F");
  doc.setTextColor(255, 255, 255);
  doc.text(pill, right - pw / 2, y + 23, { align: "center" });

  y += 31;
  // brand rule: blue to green
  const steps = 40;
  for (let i = 0; i < steps; i++) {
    const k = i / (steps - 1);
    doc.setFillColor(
      Math.round(BLUE[0] + (GREEN[0] - BLUE[0]) * k),
      Math.round(BLUE[1] + (GREEN[1] - BLUE[1]) * k),
      Math.round(BLUE[2] + (GREEN[2] - BLUE[2]) * k),
    );
    doc.rect(M + ((PAGE_W - 2 * M) / steps) * i, y, (PAGE_W - 2 * M) / steps + 0.2, 1.1, "F");
  }
  y += 8;

  // ---- details (left) and billed to / cafeteria (right)
  const colW = (PAGE_W - 2 * M - 8) / 2;
  const leftX = M;
  const rightX = M + colW + 8;
  const sectionTitle = (s: string, x: number, yy: number) => {
    doc.setFont("helvetica", "bold");
    doc.setFontSize(8);
    doc.setTextColor(...MUTED);
    doc.text(t(s.toUpperCase()), x, yy, { charSpace: 0.3 });
  };
  sectionTitle("Receipt details", leftX, y);
  let ly = y + 6;
  for (const [label, value] of receiptDetails(r)) {
    doc.setFont("helvetica", "normal");
    doc.setFontSize(9);
    doc.setTextColor(...MUTED);
    doc.text(t(label), leftX, ly);
    doc.setFont("helvetica", "bold");
    doc.setTextColor(...NAVY);
    doc.text(t(value), leftX + colW, ly, { align: "right" });
    ly += 5.6;
  }

  sectionTitle("Billed to", rightX, y);
  let ry = y + 6;
  doc.setFont("helvetica", "bold");
  doc.setFontSize(10.5);
  doc.setTextColor(...NAVY);
  doc.text(t(r.customer.name), rightX, ry);
  ry += 5;
  if (r.customer.email) {
    doc.setFont("helvetica", "normal");
    doc.setFontSize(9);
    doc.setTextColor(...MUTED);
    doc.text(t(r.customer.email), rightX, ry);
    ry += 5;
  }
  ry += 3;
  sectionTitle("Cafeteria", rightX, ry);
  ry += 6;
  doc.setFont("helvetica", "bold");
  doc.setFontSize(10.5);
  doc.setTextColor(...NAVY);
  doc.text(t(r.cafeteria.name), rightX, ry);
  ry += 5;
  doc.setFont("helvetica", "normal");
  doc.setFontSize(9);
  doc.setTextColor(...MUTED);
  if (r.cafeteria.location) {
    doc.text(doc.splitTextToSize(t(r.cafeteria.location), colW) as string[], rightX, ry);
    ry += 5;
  }
  const ful = doc.splitTextToSize(t(receiptFulfilment(r)), colW) as string[];
  doc.text(ful, rightX, ry);
  ry += ful.length * 4.4;

  y = Math.max(ly, ry) + 5;

  // ---- items table
  const cQty = M + 112;
  const cUnit = M + 145;
  const cAmt = right - 3;
  const header = () => {
    doc.setFillColor(...NAVY);
    doc.roundedRect(M, y, PAGE_W - 2 * M, 8, 1.5, 1.5, "F");
    doc.setFont("helvetica", "bold");
    doc.setFontSize(8.5);
    doc.setTextColor(255, 255, 255);
    doc.text("ITEM", M + 3, y + 5.4);
    doc.text("QTY", cQty, y + 5.4, { align: "center" });
    doc.text("UNIT PRICE", cUnit, y + 5.4, { align: "right" });
    doc.text("AMOUNT", cAmt, y + 5.4, { align: "right" });
    y += 8;
  };
  header();
  r.items.forEach((it, i) => {
    const name = doc.splitTextToSize(t(it.name), 100) as string[];
    const h = Math.max(8, name.length * 4.4 + 3.6);
    if (y + h > PAGE_H - 40) {
      doc.addPage();
      y = M;
      header();
    }
    if (i % 2 === 1) {
      doc.setFillColor(...SOFT);
      doc.rect(M, y, PAGE_W - 2 * M, h, "F");
    }
    doc.setFont("helvetica", "normal");
    doc.setFontSize(9.5);
    doc.setTextColor(...NAVY);
    doc.text(name, M + 3, y + 5.3);
    doc.text(String(it.qty), cQty, y + 5.3, { align: "center" });
    doc.text(t(formatLKR(it.unitPrice)), cUnit, y + 5.3, { align: "right" });
    doc.setFont("helvetica", "bold");
    doc.text(t(formatLKR(it.amount)), cAmt, y + 5.3, { align: "right" });
    y += h;
  });
  doc.setDrawColor(...LINE);
  doc.setLineWidth(0.3);
  doc.line(M, y, right, y);
  y += 10;

  // ---- totals (right) and payment box (left)
  if (y > PAGE_H - 95) {
    doc.addPage();
    y = M;
  }
  const totalsX = M + 98;
  let ty = y;
  for (const row of receiptTotals(r)) {
    if (row.strong) {
      doc.setFillColor(...(r.kind === "payment" ? GREEN : AMBER));
      doc.roundedRect(totalsX - 3, ty - 4.8, right - totalsX + 3, 10, 1.5, 1.5, "F");
      doc.setFont("helvetica", "bold");
      doc.setFontSize(11);
      doc.setTextColor(255, 255, 255);
      doc.text(t(row.label), totalsX, ty + 1.6);
      doc.text(t(row.value), cAmt, ty + 1.6, { align: "right" });
      ty += 10;
    } else {
      doc.setFont("helvetica", "normal");
      doc.setFontSize(9.5);
      doc.setTextColor(...MUTED);
      doc.text(t(row.label), totalsX, ty);
      doc.setTextColor(...NAVY);
      doc.text(t(row.value), cAmt, ty, { align: "right" });
      ty += 4.6;
      if (row.note) {
        doc.setFontSize(7.5);
        doc.setTextColor(...MUTED);
        doc.text(t(row.note), totalsX, ty);
        ty += 4.4;
      } else ty += 1.2;
    }
  }

  const boxW = totalsX - M - 10;
  doc.setFillColor(...SOFT);
  doc.setDrawColor(...LINE);
  const boxRows: [string, string][] = [
    ["Payment method", r.payment.methodLabel],
    ["Payment status", r.payment.statusLabel],
    [r.kind === "payment" ? "Amount paid" : "Amount due", formatLKR(r.kind === "payment" ? r.amountPaid : r.total)],
  ];
  const methodLines = doc.splitTextToSize(t(boxRows[0][1]), boxW - 8) as string[];
  const boxH = 10 + methodLines.length * 4.2 + 2 * 9;
  doc.roundedRect(M, y - 5, boxW, boxH, 2, 2, "FD");
  let by = y + 0.5;
  boxRows.forEach(([label, value], i) => {
    doc.setFont("helvetica", "normal");
    doc.setFontSize(7.5);
    doc.setTextColor(...MUTED);
    doc.text(t(label.toUpperCase()), M + 4, by);
    doc.setFont("helvetica", "bold");
    doc.setFontSize(9.5);
    doc.setTextColor(...(i === 1 ? statusColour(r) : NAVY));
    const lines = i === 0 ? methodLines : [t(value)];
    doc.text(lines, M + 4, by + 4.3);
    by += 4.3 + lines.length * 4.2 + 1.2;
  });

  y = Math.max(ty, y - 5 + boxH) + 6;

  // ---- notes
  const notes = receiptNotes(r);
  if (notes.length) {
    doc.setFont("helvetica", "normal");
    doc.setFontSize(8.5);
    for (const n of notes) {
      const lines = doc.splitTextToSize(t(n), PAGE_W - 2 * M - 6) as string[];
      if (y + lines.length * 4 > PAGE_H - 34) {
        doc.addPage();
        y = M;
      }
      doc.setTextColor(...(r.kind === "order" && n === notes[0] ? AMBER : MUTED));
      doc.text("*", M, y);
      doc.text(lines, M + 4, y);
      y += lines.length * 4 + 1.6;
    }
    y += 2;
  }

  // ---- thank-you
  if (y > PAGE_H - 40) {
    doc.addPage();
    y = M;
  }
  doc.setDrawColor(...LINE);
  doc.line(M, y, right, y);
  y += 8;
  doc.setFont("helvetica", "bold");
  doc.setFontSize(12);
  doc.setTextColor(...GREEN);
  doc.text("Thank you for ordering with J-Eats!", PAGE_W / 2, y, { align: "center" });
  y += 5.5;
  doc.setFont("helvetica", "normal");
  doc.setFontSize(9);
  doc.setTextColor(...MUTED);
  doc.text("Enjoy your meal. Questions about this receipt? Use Help in the J-Eats app and quote the receipt number.", PAGE_W / 2, y, {
    align: "center",
  });

  // ---- footer on every page
  const pages = doc.getNumberOfPages();
  for (let p = 1; p <= pages; p++) {
    doc.setPage(p);
    doc.setFont("helvetica", "normal");
    doc.setFontSize(7.5);
    doc.setTextColor(...MUTED);
    doc.text(t(`J-Eats · ${receiptTitle(r)} ${r.receiptNumber} · Order ${r.orderId} · Amounts in LKR`), M, PAGE_H - 10);
    doc.text(`Page ${p} of ${pages}`, right, PAGE_H - 10, { align: "right" });
  }
  return doc;
}

/** The logo as a small JPEG data URL (the 1600 px original would make every PDF heavy). */
async function logoDataUrl(): Promise<string> {
  const img = new Image();
  img.decoding = "async";
  img.src = RECEIPT_LOGO_SRC;
  await img.decode();
  const size = 360;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("no canvas");
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, size, size);
  ctx.drawImage(img, 0, 0, size, size);
  return canvas.toDataURL("image/jpeg", 0.9);
}

/** Build the PDF and save it as JEats_Receipt_<order>.pdf. Throws if the logo or jsPDF can't load. */
export async function downloadReceiptPdf(r: Receipt): Promise<void> {
  const [{ jsPDF }, logo] = await Promise.all([import("jspdf"), logoDataUrl()]);
  const doc = buildReceiptPdf(jsPDF, r, logo);
  doc.save(receiptFileName(r));
}
