"use client";

import { Button, buttonClass } from "@/components/ui/Button";
import { getOrderReceipt } from "@/lib/api/receipts";
import { RECEIPT_LOGO_SRC, downloadReceiptPdf } from "@/lib/receiptPdf";
import { ReceiptUnavailable, type Receipt, type ReceiptUnavailableCode } from "@/lib/receipt";
import { Download, Loader2, Printer, Receipt as ReceiptIcon } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ReceiptDocument } from "./ReceiptDocument";

/** Download Receipt (PDF) and Print Receipt, for a receipt already fetched from the API. */
export function ReceiptActions({ receipt, className }: { receipt: Receipt; className?: string }) {
  const [busy, setBusy] = useState<"" | "pdf" | "print">("");
  const [error, setError] = useState("");

  async function download() {
    setBusy("pdf");
    setError("");
    try {
      await downloadReceiptPdf(receipt);
    } catch {
      setError("Couldn't create the PDF. Check your connection and try again.");
    } finally {
      setBusy("");
    }
  }

  async function print() {
    setBusy("print");
    setError("");
    try {
      // Make sure the logo is ready before the print dialog takes its snapshot.
      const img = new Image();
      img.src = RECEIPT_LOGO_SRC;
      await img.decode().catch(() => undefined);
      window.print();
    } finally {
      setBusy("");
    }
  }

  return (
    <div className={`no-print ${className ?? ""}`}>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => void download()} disabled={busy !== ""} aria-label={`Download receipt ${receipt.receiptNumber} as PDF`}>
          {busy === "pdf" ? <Loader2 aria-hidden className="h-4 w-4 animate-spin" /> : <Download aria-hidden className="h-4 w-4" />}
          Download Receipt
        </Button>
        <Button variant="outline" onClick={() => void print()} disabled={busy !== ""}>
          <Printer aria-hidden className="h-4 w-4" />
          Print Receipt
        </Button>
      </div>
      {error && (
        <p role="alert" className="note-danger mt-2 rounded-xl px-3 py-2 text-sm">
          {error}
        </p>
      )}
    </div>
  );
}

export type ReceiptState =
  | { status: "loading" }
  | { status: "ready"; receipt: Receipt }
  | { status: "unavailable"; code: ReceiptUnavailableCode; message: string }
  | { status: "error"; message: string };

/**
 * Loads one order's receipt from the API. With `pollWhilePending`, keeps asking every few seconds while
 * the gateway hasn't confirmed the payment yet (the PayHere return page arrives before its notification).
 */
export function useOrderReceipt(orderId: string | null, pollWhilePending = false): ReceiptState & { reload: () => void } {
  const [state, setState] = useState<ReceiptState>({ status: "loading" });
  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    let live = true;
    if (!orderId) {
      Promise.resolve().then(() => live && setState({ status: "error", message: "No order was given." }));
      return () => {
        live = false;
      };
    }
    getOrderReceipt(orderId)
      .then((receipt) => live && setState({ status: "ready", receipt }))
      .catch((err: unknown) => {
        if (!live) return;
        if (err instanceof ReceiptUnavailable) setState({ status: "unavailable", code: err.code, message: err.message });
        else setState({ status: "error", message: err instanceof Error ? err.message : "Couldn't load the receipt." });
      });
    return () => {
      live = false;
    };
  }, [orderId, tick]);

  const waiting = pollWhilePending && state.status === "unavailable" && state.code === "payment_pending";
  useEffect(() => {
    if (!waiting) return;
    const t = window.setTimeout(reload, 3000);
    return () => window.clearTimeout(t);
  }, [waiting, reload, state]);

  return { ...state, reload };
}

/** The receipt with its buttons, or a clear message when there is none. */
export function ReceiptPanel({ orderId }: { orderId: string | null }) {
  const state = useOrderReceipt(orderId);
  if (state.status === "loading") {
    return (
      <div className="mx-auto max-w-[794px] space-y-3" aria-busy>
        <div className="skeleton h-10 w-72 rounded-full" />
        <div className="skeleton h-[560px] rounded-2xl" />
      </div>
    );
  }
  if (state.status !== "ready") {
    return (
      <div className="panel mx-auto max-w-xl p-6 text-center">
        <ReceiptIcon aria-hidden className="mx-auto h-8 w-8 text-muted" />
        <p className="mt-3 font-display text-lg font-bold">No receipt for this order</p>
        <p className="mt-1 text-sm text-muted">{state.status === "error" ? (state.message === "Order not found." ? "We couldn't find this order on your account." : state.message) : state.message}</p>
        <Link href="/customer/orders" className={buttonClass({ variant: "outline", size: "sm", className: "mt-4" })}>
          Back to my orders
        </Link>
      </div>
    );
  }
  return (
    <div className="space-y-4">
      <div className="mx-auto flex max-w-[794px] flex-wrap items-center justify-between gap-3">
        <ReceiptActions receipt={state.receipt} />
        <Link href={`/customer/track?id=${state.receipt.orderId}`} className={buttonClass({ variant: "ghost", size: "sm", className: "no-print" })}>
          Order details
        </Link>
      </div>
      <ReceiptDocument receipt={state.receipt} />
    </div>
  );
}
