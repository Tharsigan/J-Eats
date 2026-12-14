"use client";

import { formatLKR, formatReceiptDate, receiptTitle, receiptTotals, type Receipt } from "@/lib/receipt";
import { RECEIPT_LOGO_SRC, receiptDetails, receiptFulfilment, receiptNotes } from "@/lib/receiptPdf";

/**
 * The receipt as a sheet of paper: the same content and order as the PDF. It is always light (paper)
 * in either theme, and it is the only thing that prints (see .jeats-receipt in globals.css).
 */
export function ReceiptDocument({ receipt: r }: { receipt: Receipt }) {
  const notes = receiptNotes(r);
  const tone = r.kind === "order" ? "due" : r.payment.status === "paid" || r.payment.status === "pending" ? "paid" : "refund";
  return (
    <article className="jeats-receipt" data-receipt-print aria-label={`${receiptTitle(r)} ${r.receiptNumber}`}>
      <header className="rc-head">
        <div className="rc-brand">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={RECEIPT_LOGO_SRC} alt="J-Eats logo" className="rc-logo" width={88} height={88} />
          <div>
            <p className="rc-name">J-Eats</p>
            <p className="rc-sub">Japura Eats · Campus food ordering</p>
            <p className="rc-sub">University of Sri Jayewardenepura</p>
          </div>
        </div>
        <div className="rc-title">
          <h2>{receiptTitle(r)}</h2>
          <p className="rc-no">No. {r.receiptNumber}</p>
          <span className={`rc-pill rc-${tone}`}>{r.payment.statusLabel}</span>
        </div>
      </header>
      <div className="rc-rule" aria-hidden />

      <div className="rc-grid">
        <section>
          <h3 className="rc-label">Receipt details</h3>
          <dl className="rc-dl">
            {receiptDetails(r).map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
        </section>
        <section>
          <h3 className="rc-label">Billed to</h3>
          <p className="rc-strong">{r.customer.name}</p>
          {r.customer.email && <p className="rc-muted">{r.customer.email}</p>}
          <h3 className="rc-label rc-gap">Cafeteria</h3>
          <p className="rc-strong">{r.cafeteria.name}</p>
          {r.cafeteria.location && <p className="rc-muted">{r.cafeteria.location}</p>}
          <p className="rc-muted">{receiptFulfilment(r)}</p>
        </section>
      </div>

      <table className="rc-table">
        <thead>
          <tr>
            <th scope="col">Item</th>
            <th scope="col" className="rc-c">Qty</th>
            <th scope="col" className="rc-r rc-unit">Unit price</th>
            <th scope="col" className="rc-r">Amount</th>
          </tr>
        </thead>
        <tbody>
          {r.items.map((it, i) => (
            <tr key={`${it.name}-${i}`}>
              <td>
                {it.name}
                <span className="rc-unit-inline">
                  {it.qty} × {formatLKR(it.unitPrice)}
                </span>
              </td>
              <td className="rc-c">{it.qty}</td>
              <td className="rc-r rc-unit">{formatLKR(it.unitPrice)}</td>
              <td className="rc-r rc-strong">{formatLKR(it.amount)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="rc-bottom">
        <dl className="rc-paybox">
          <div>
            <dt>Payment method</dt>
            <dd>{r.payment.methodLabel}</dd>
          </div>
          <div>
            <dt>Payment status</dt>
            <dd className={`rc-t-${tone}`}>{r.payment.statusLabel}</dd>
          </div>
          <div>
            <dt>{r.kind === "payment" ? "Amount paid" : "Amount due"}</dt>
            <dd>{formatLKR(r.kind === "payment" ? r.amountPaid : r.total)}</dd>
          </div>
        </dl>
        <dl className="rc-totals">
          {receiptTotals(r).map((row) => (
            <div key={row.label} className={row.strong ? `rc-total rc-${tone === "due" ? "due" : "paid"}` : undefined}>
              <dt>
                {row.label}
                {row.note && <small>{row.note}</small>}
              </dt>
              <dd>{row.value}</dd>
            </div>
          ))}
        </dl>
      </div>

      {notes.length > 0 && (
        <ul className="rc-notes">
          {notes.map((n, i) => (
            <li key={i} className={r.kind === "order" && i === 0 ? "rc-t-due" : undefined}>
              {n}
            </li>
          ))}
        </ul>
      )}

      <footer className="rc-foot">
        <p className="rc-thanks">Thank you for ordering with J-Eats!</p>
        <p className="rc-muted">Enjoy your meal. Questions about this receipt? Use Help in the J-Eats app and quote the receipt number.</p>
        <p className="rc-fine">
          {receiptTitle(r)} {r.receiptNumber} · Order {r.orderId} · Amounts in LKR
          {r.paidAt ? ` · Paid ${formatReceiptDate(r.paidAt)}` : ""}
        </p>
      </footer>
    </article>
  );
}
