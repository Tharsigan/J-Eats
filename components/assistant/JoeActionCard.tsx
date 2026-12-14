"use client";

import {
  cancelAssistantAction,
  confirmAssistantAction,
  getAssistantAction,
  updateAssistantAction,
  type AssistantActionChanges,
} from "@/lib/api/assistant";
import { ApiError, goToCheckout } from "@/lib/api/client";
import { GeoError, requestFix } from "@/lib/geolocation";
import { useJoeStore } from "@/lib/stores/assistant";
import { useCartStore } from "@/lib/stores/cart";
import type { AssistantActionCard, AssistantActionLine } from "@/lib/types";
import { cn, formatRs } from "@/lib/utils";
import { CheckCircle2, Clock, Crosshair, Loader2, Minus, Plus, XCircle } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useState } from "react";

/**
 * An action Joe prepared: a summary the user can change, then Confirm. Every
 * figure is the server's (re-quoted on each change); Confirm runs the normal
 * J-Eats route as the user and the card comes back with the verified result.
 */
const MISSING: Record<string, string> = {
  fulfillment: "Pickup or delivery",
  slot: "A time slot",
  payment: "How you'll pay",
  destination: "Where to deliver: your current location or a building",
  description: "What went wrong (a sentence or two)",
};
const PAY_LABEL: Record<string, string> = { wallet: "Wallet", cash: "Cash", card: "Card" };

function safeHref(href?: string | null) {
  return href && href.startsWith("/") && !href.startsWith("//") ? href : undefined;
}

function Chip({ on, children, onClick, disabled }: { on: boolean; children: React.ReactNode; onClick: () => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={on}
      disabled={disabled}
      onClick={onClick}
      className={cn(
        "rounded-full border px-3 py-1 text-xs font-semibold transition disabled:opacity-50",
        on ? "border-brand bg-brand text-on-brand" : "border-border bg-surface hover:border-brand/40 hover:text-brand",
      )}
    >
      {children}
    </button>
  );
}

function Lines({ lines, editable, busy, onQty }: {
  lines: AssistantActionLine[];
  editable: boolean;
  busy: boolean;
  onQty: (itemId: string, q: number) => void;
}) {
  return (
    <ul className="space-y-2">
      {lines.map((l) => (
        <li key={l.itemId} className="flex items-center gap-2">
          <span className="relative h-9 w-9 shrink-0 overflow-hidden rounded-lg">
            <Image src={l.image} alt="" fill sizes="36px" className="object-cover" />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate font-medium">{l.name}</span>
            <span className="block text-[11px] text-muted">{formatRs(l.unitPrice)} each</span>
          </span>
          {editable ? (
            <span className="flex items-center gap-1">
              <button
                type="button"
                aria-label={`One less ${l.name}`}
                disabled={busy}
                onClick={() => onQty(l.itemId, l.quantity - 1)}
                className="rounded-full border border-border p-1 hover:border-brand/40 disabled:opacity-50"
              >
                <Minus className="h-3 w-3" />
              </button>
              <span className="w-5 text-center text-xs font-semibold">{l.quantity}</span>
              <button
                type="button"
                aria-label={`One more ${l.name}`}
                disabled={busy || l.quantity >= Math.min(20, l.stock)}
                onClick={() => onQty(l.itemId, l.quantity + 1)}
                className="rounded-full border border-border p-1 hover:border-brand/40 disabled:opacity-50"
              >
                <Plus className="h-3 w-3" />
              </button>
            </span>
          ) : (
            <span className="text-xs text-muted">× {l.quantity}</span>
          )}
          <span className="w-16 text-right text-xs font-semibold">{formatRs(l.lineTotal)}</span>
        </li>
      ))}
    </ul>
  );
}

function confirmLabel(card: AssistantActionCard) {
  const q = card.quote;
  switch (card.actionKind) {
    case "place_order":
      return `Place order · ${formatRs(q.payNow ?? q.subtotal ?? 0)}`;
    case "add_to_cart":
      return "Add to cart";
    case "complaint":
      return "Send report";
    case "job_action":
      return q.actionLabel ?? "Confirm";
    case "order_step":
      return q.targetLabel ?? "Confirm";
  }
}

export function JoeActionCard({ card, onNavigate }: { card: AssistantActionCard; onNavigate?: () => void }) {
  const replaceCard = useJoeStore((s) => s.replaceCard);
  const setFlash = useJoeStore((s) => s.setFlash);
  const addToCart = useCartStore((s) => s.add);
  const [busy, setBusy] = useState<null | "edit" | "confirm" | "cancel">(null);
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [locating, setLocating] = useState(false);
  const [description, setDescription] = useState(card.quote.description ?? "");
  const q = card.quote;
  const open = card.status === "proposed";
  const editable = open && card.editable;

  const run = async (kind: "edit" | "confirm" | "cancel", fn: () => Promise<AssistantActionCard>) => {
    setBusy(kind);
    setError(null);
    try {
      const next = await fn();
      replaceCard(next);
      return next;
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "That didn't work. Please try again.");
      // The action may have changed elsewhere (another tab, expired): show the server's copy.
      if (err instanceof ApiError && (err.status === 409 || err.status === 404)) {
        await getAssistantAction(card.id).then(replaceCard).catch(() => {});
      }
      if (kind === "confirm") setFlash("error");
      return null;
    } finally {
      setBusy(null);
    }
  };

  const edit = (changes: AssistantActionChanges) => void run("edit", () => updateAssistantAction(card.id, changes));

  const confirm = async () => {
    setAsking(false);
    const next = await run("confirm", () => confirmAssistantAction(card.id));
    if (!next) return;
    setFlash(next.status !== "succeeded" ? "error" : next.actionKind === "place_order" ? "celebrating" : "happy");
    // Add to cart happens in this browser (the cart lives here), with the lines the server priced.
    if (next.status === "succeeded" && next.result?.clientAction === "add_to_cart") {
      for (const l of next.result.lines ?? []) {
        addToCart({
          itemId: l.itemId,
          name: l.name,
          image: l.image,
          unitPrice: l.unitPrice,
          quantity: l.quantity,
          spice: l.spice,
          notes: "",
          fulfillment: "pickup",
          slotId: null,
          vendorId: l.vendorId,
          vendorName: l.vendorName ?? undefined,
        });
      }
    }
  };

  /** The phone's position for "My current location": asked only when tapped; the server checks it. */
  const locateMe = async () => {
    setError(null);
    setLocating(true);
    try {
      const fix = await requestFix(true, { timeoutMs: 15_000, maximumAgeMs: 60_000 });
      edit({ currentLocation: { lat: fix.lat, lng: fix.lng } });
    } catch (err) {
      const kind = err instanceof GeoError ? err.kind : "unavailable";
      setError(
        kind === "denied"
          ? "Location is blocked for J-Eats. Allow it in your browser, or choose a building."
          : kind === "unsupported"
            ? "This browser can't share your location. Choose a building instead."
            : "Couldn't get your location. Try again, or choose a building.",
      );
    } finally {
      setLocating(false);
    }
  };
  const result = card.result;
  const resultHref = safeHref(result?.href);

  return (
    <div
      className={cn(
        "w-full space-y-3 rounded-2xl border bg-surface p-3 text-sm",
        card.status === "succeeded" ? "border-brand/50" : card.status === "failed" ? "border-danger/50" : "border-border",
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="font-semibold">{card.title}</p>
        {open && <span className="rounded-full bg-surface-2 px-2 py-0.5 text-[11px] font-semibold text-muted">Not done yet</span>}
        {card.status === "succeeded" && (
          <span className="inline-flex items-center gap-1 text-xs font-semibold text-brand">
            <CheckCircle2 className="h-3.5 w-3.5" /> Done
          </span>
        )}
        {card.status === "failed" && (
          <span className="inline-flex items-center gap-1 text-xs font-semibold text-danger">
            <XCircle className="h-3.5 w-3.5" /> Didn&apos;t go through
          </span>
        )}
        {(card.status === "cancelled" || card.status === "expired") && (
          <span className="text-xs font-semibold capitalize text-muted">{card.status}</span>
        )}
        {card.status === "running" && <Loader2 className="h-4 w-4 animate-spin text-muted" />}
      </div>

      {/* what the action is about */}
      {q.lines && (
        <Lines lines={q.lines} editable={editable} busy={!!busy} onQty={(id, n) => edit({ quantities: { [id]: Math.max(0, n) } })} />
      )}
      {card.actionKind === "complaint" && (
        <p className="text-xs text-muted">
          Order {q.orderId} · {q.vendorName} · {q.items}
        </p>
      )}
      {card.actionKind === "job_action" && (
        <p className="text-xs text-muted">
          {q.orderId && `Order ${q.orderId} · `}
          {q.from} → {q.to}
          {q.distanceM != null && ` · ${(q.distanceM / 1000).toFixed(1)} km`}
          {!!q.cashFee && ` · ${formatRs(q.cashFee)} cash fee`}
        </p>
      )}
      {card.actionKind === "order_step" && (
        <p className="text-xs text-muted">
          Order {q.orderId} · {q.fulfillment} {q.slot && `· ${q.slot}`} · {q.items}
        </p>
      )}

      {/* the choices, while it's still open */}
      {open && card.actionKind === "place_order" && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="w-16 text-[11px] text-muted">Get it</span>
            {(["pickup", "delivery"] as const).map((f) => (
              <Chip key={f} on={q.fulfillment === f} disabled={!!busy} onClick={() => edit({ fulfillment: f })}>
                {f === "pickup" ? "Pickup" : "Delivery"}
              </Chip>
            ))}
          </div>
          {q.fulfillment === "delivery" && (
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="w-16 shrink-0 text-[11px] text-muted">To</span>
                <Chip on={!!q.usesCurrentLocation} disabled={!!busy || locating} onClick={() => void locateMe()}>
                  <span className="inline-flex items-center gap-1">
                    {locating ? <Loader2 className="h-3 w-3 animate-spin" /> : <Crosshair className="h-3 w-3" />}
                    My current location
                  </span>
                </Chip>
              </div>
              <label className="flex items-center gap-1.5">
                <span className="w-16 shrink-0 text-[11px] text-muted">or</span>
                <select
                  value={q.building ?? ""}
                  disabled={!!busy}
                  aria-label="Choose a building"
                  onChange={(e) => e.target.value && edit({ building: e.target.value })}
                  className="min-w-0 flex-1 rounded-xl border border-border bg-bg-elevated px-2 py-1.5 text-xs"
                >
                  <option value="">Choose a building</option>
                  {(q.options?.buildings ?? []).map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} · {b.kind}
                    </option>
                  ))}
                </select>
              </label>
              {q.destination && (
                <p className="pl-[4.4rem] text-[11px] text-muted">
                  Rider goes to: <span className="font-semibold text-text">{q.destination}</span>
                </p>
              )}
            </div>
          )}
          <label className="flex items-center gap-1.5">
            <span className="w-16 shrink-0 text-[11px] text-muted">Time</span>
            <select
              value={q.slot ?? ""}
              disabled={!!busy}
              onChange={(e) => e.target.value && edit({ slot: e.target.value })}
              className="min-w-0 flex-1 rounded-xl border border-border bg-bg-elevated px-2 py-1.5 text-xs"
            >
              <option value="">Choose a time slot</option>
              {(q.options?.slots ?? []).map((s) => (
                <option key={s.id} value={s.id} disabled={!s.available}>
                  {s.label}
                  {!s.available && s.hint ? ` (${s.hint})` : ""}
                </option>
              ))}
            </select>
          </label>
          {q.preOrder && q.date && <p className="pl-[4.4rem] text-[11px] text-muted">Pre-order for {q.date}</p>}
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="w-16 text-[11px] text-muted">Pay with</span>
            {(q.options?.payments ?? []).map((p) => (
              <Chip key={p} on={q.payment === p} disabled={!!busy} onClick={() => edit({ payment: p })}>
                {PAY_LABEL[p] ?? p}
                {p === "wallet" && q.walletBalance != null && ` (${formatRs(q.walletBalance)})`}
              </Chip>
            ))}
          </div>
          <dl className="space-y-0.5 border-t border-border pt-2 text-xs">
            <div className="flex justify-between">
              <dt className="text-muted">Food ({q.vendorName})</dt>
              <dd>{formatRs(q.subtotal ?? 0)}</dd>
            </div>
            {!!q.riderFee && (
              <div className="flex justify-between">
                <dt className="text-muted">Rider fee (cash to the rider)</dt>
                <dd>{formatRs(q.riderFee)}</dd>
              </div>
            )}
            <div className="flex justify-between font-semibold">
              <dt>To pay now</dt>
              <dd>{formatRs(q.payNow ?? q.subtotal ?? 0)}</dd>
            </div>
          </dl>
        </div>
      )}
      {open && card.actionKind === "add_to_cart" && q.subtotal != null && (
        <p className="flex justify-between border-t border-border pt-2 text-xs font-semibold">
          <span>Subtotal</span> <span>{formatRs(q.subtotal)}</span>
        </p>
      )}
      {open && card.actionKind === "complaint" && (
        <div className="space-y-2">
          <div className="flex flex-wrap gap-1.5">
            {(q.categories ?? []).map((c) => (
              <Chip key={c.id} on={q.category === c.id} disabled={!!busy} onClick={() => edit({ category: c.id })}>
                {c.label}
              </Chip>
            ))}
          </div>
          <textarea
            value={description}
            rows={3}
            maxLength={1000}
            disabled={!!busy}
            aria-label="What went wrong"
            placeholder="What went wrong?"
            onChange={(e) => setDescription(e.target.value)}
            onBlur={() => description !== (q.description ?? "") && edit({ description })}
            className="w-full resize-none rounded-xl border border-border bg-bg-elevated px-2.5 py-2 text-xs"
          />
        </div>
      )}

      {/* what still blocks it */}
      {open && (q.missing.length > 0 || q.problems.length > 0) && (
        <ul className="space-y-1 text-xs">
          {q.missing.map((m) => (
            <li key={m} className="text-muted">
              Still needed: {MISSING[m] ?? m}
            </li>
          ))}
          {q.problems.map((p) => (
            <li key={p} className="text-danger">
              {p}
            </li>
          ))}
        </ul>
      )}
      {open && q.notes.length > 0 && <p className="text-[11px] text-muted">{q.notes.join(" ")}</p>}

      {/* the outcome */}
      {card.status === "succeeded" && result && (
        <div className="space-y-2 text-xs">
          {result.orders?.length ? (
            <p>
              Order {result.orders.map((o) => o.id).join(", ")} is placed ({result.orders[0].status}).
              {result.total != null && ` Total ${formatRs(result.total)}.`}
            </p>
          ) : result.clientAction === "add_to_cart" ? (
            <p>Added to your cart.</p>
          ) : result.complaintId ? (
            <p>Report sent for order {result.orderId}. An admin will answer in My Orders.</p>
          ) : result.jobStatus ? (
            <p>Job for order {result.orderId} is now {result.jobStatus}.</p>
          ) : result.orderStatus ? (
            <p>
              Order {result.orderId} is now {result.orderStatus}.
            </p>
          ) : null}
          {result.payAtCafeteriaBy && <p className="text-muted">Pay at the cafeteria counter by {result.payAtCafeteriaBy}.</p>}
          <div className="flex flex-wrap gap-2">
            {result.checkout && (
              <button
                type="button"
                onClick={() => void goToCheckout(result.checkout!)}
                className="rounded-full bg-brand px-3 py-1.5 font-semibold text-on-brand hover:bg-brand-hover"
              >
                Pay by card
              </button>
            )}
            {resultHref && (
              <Link
                href={resultHref}
                onClick={onNavigate}
                className="rounded-full border border-brand/40 px-3 py-1.5 font-semibold text-brand hover:bg-brand/10"
              >
                {result.orders?.length ? "View order" : result.clientAction ? "View cart" : "Open"}
              </Link>
            )}
          </div>
        </div>
      )}
      {card.status === "failed" && <p className="text-xs text-danger">{result?.message ?? "J-Eats didn't accept it."}</p>}
      {card.status === "expired" && <p className="text-xs text-muted">This expired. Ask Joe again to start over.</p>}

      {error && <p className="text-xs text-danger">{error}</p>}

      {/* confirm / cancel */}
      {open && (
        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-2">
          {asking ? (
            <>
              <span className="flex-1 text-xs font-semibold">Are you sure?</span>
              <button
                type="button"
                onClick={() => void confirm()}
                className="rounded-full bg-brand px-3 py-1.5 text-xs font-semibold text-on-brand hover:bg-brand-hover"
              >
                Yes, {confirmLabel(card).toLowerCase()}
              </button>
              <button type="button" onClick={() => setAsking(false)} className="rounded-full px-3 py-1.5 text-xs font-semibold text-muted hover:text-text">
                Back
              </button>
            </>
          ) : (
            <>
              <button
                type="button"
                disabled={!q.ready || !!busy}
                onClick={() => setAsking(true)}
                className="inline-flex items-center gap-1.5 rounded-full bg-brand px-3 py-1.5 text-xs font-semibold text-on-brand hover:bg-brand-hover disabled:opacity-50"
              >
                {busy === "confirm" || busy === "edit" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null}
                {confirmLabel(card)}
              </button>
              <button
                type="button"
                disabled={!!busy}
                onClick={() => void run("cancel", () => cancelAssistantAction(card.id))}
                className="rounded-full px-3 py-1.5 text-xs font-semibold text-muted hover:text-danger disabled:opacity-50"
              >
                Cancel
              </button>
              {card.expiresAt && (
                <span className="ml-auto inline-flex items-center gap-1 text-[11px] text-muted">
                  <Clock className="h-3 w-3" />
                  until {new Date(card.expiresAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                </span>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
