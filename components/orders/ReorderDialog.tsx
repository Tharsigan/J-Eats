"use client";

import { Modal } from "@/components/events/Modal";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { QuantityStepper } from "@/components/ui/QuantityStepper";
import { SafeImage } from "@/components/ui/SafeImage";
import { checkReorder, getReorderQuote, type ReorderLine, type ReorderPick } from "@/lib/api/reorder";
import { useApi } from "@/lib/hooks/useApi";
import { cartVendor } from "@/lib/orderRules";
import { useCartStore } from "@/lib/stores/cart";
import { useNotifyStore } from "@/lib/stores/notifications";
import type { CartLine, MenuItem, Order } from "@/lib/types";
import { formatRs } from "@/lib/utils";
import { CircleAlert, Plus, RotateCcw, ShoppingBag, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useId, useMemo, useState } from "react";

type Draft = ReorderPick & { key: string; name: string; image: string; unitPrice: number; maxQty: number };

const STATUS_TEXT: Record<ReorderLine["status"], string> = {
  available: "Available",
  out_of_stock: "Sold out",
  unavailable: "Unavailable",
  discontinued: "Discontinued",
};

/**
 * Reorder a finished order: edit quantities, remove lines, add more of the same cafeteria's food,
 * then put it in the cart. Prices are today's; checkout (unchanged) prices everything again and
 * places the order only when the customer confirms there.
 */
export function ReorderDialog({ order, onClose }: { order: Order; onClose: () => void }) {
  const titleId = useId();
  const router = useRouter();
  const toast = useNotifyStore((s) => s.push);
  const cart = useCartStore((s) => s.lines);
  const clearCart = useCartStore((s) => s.clear);
  const addToCart = useCartStore((s) => s.add);
  const { data: quote, loading, error: loadError, reload } = useApi(() => getReorderQuote(order.id), [order.id], 60_000);
  // null until the quote arrives; then the customer's edits.
  const [draft, setDraft] = useState<Draft[] | null>(null);
  const [showMenu, setShowMenu] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [replaceAsk, setReplaceAsk] = useState(false);

  const initial = useMemo<Draft[]>(
    () =>
      (quote?.lines ?? [])
        .filter((l) => l.status === "available" && l.maxQty > 0)
        .map((l) => ({
          key: `${l.itemId}|${l.spice}|${l.notes}`,
          itemId: l.itemId,
          name: l.name,
          image: l.image,
          unitPrice: l.unitPrice,
          maxQty: l.maxQty,
          quantity: Math.min(l.qty, l.maxQty),
          spice: l.spice,
          notes: l.notes,
        })),
    [quote],
  );
  const lines = draft ?? initial;
  const unavailable = (quote?.lines ?? []).filter((l) => l.status !== "available" || l.maxQty <= 0);
  const subtotal = lines.reduce((n, l) => n + l.unitPrice * l.quantity, 0);
  const itemCount = lines.reduce((n, l) => n + l.quantity, 0);
  const inDraft = new Set(lines.map((l) => l.itemId));
  const extras = (quote?.menu ?? []).filter((m) => !inDraft.has(m.id));

  const edit = (next: Draft[]) => {
    setError("");
    setDraft(next);
  };
  const usedOf = (itemId: string, except?: string) =>
    lines.filter((l) => l.itemId === itemId && l.key !== except).reduce((n, l) => n + l.quantity, 0);

  function addExtra(m: MenuItem) {
    const max = Math.min(m.stock, m.maxPerOrder);
    if (max < 1) return;
    edit([
      ...lines,
      { key: `${m.id}|medium|`, itemId: m.id, name: m.name, image: m.image, unitPrice: m.price, maxQty: max, quantity: 1, spice: "medium", notes: "" },
    ]);
  }

  async function addToCartNow(replace: boolean) {
    if (!quote || !lines.length) return;
    const current = cartVendor(cart);
    if (current && current.id !== quote.vendorId && !replace) {
      setReplaceAsk(true);
      return;
    }
    setBusy(true);
    setError("");
    try {
      // Lines of the same cafeteria already in the cart count towards stock and limits too.
      const keep = current && current.id === quote.vendorId && !replace ? cart : [];
      const picks: ReorderPick[] = [
        ...keep.map((l) => ({ itemId: l.itemId, quantity: l.quantity, spice: l.spice, notes: l.notes })),
        ...lines.map(({ itemId, quantity, spice, notes }) => ({ itemId, quantity, spice, notes })),
      ];
      const checked = await checkReorder(order.id, picks);
      const fulfillment = keep[0]?.fulfillment ?? order.fulfillment ?? "pickup";
      clearCart();
      for (const l of checked.lines) {
        const line: Omit<CartLine, "id"> = {
          itemId: l.itemId,
          vendorId: checked.vendorId,
          vendorName: checked.vendorName,
          name: l.name,
          image: l.image,
          unitPrice: l.unitPrice,
          quantity: l.quantity,
          spice: l.spice,
          notes: l.notes,
          fulfillment,
          slotId: null,
        };
        addToCart(line);
      }
      toast("Added to cart", `${itemCount} item${itemCount === 1 ? "" : "s"} from ${checked.vendorName} · review and place the order at checkout.`);
      onClose();
      router.push("/customer/pre-orders");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't add these items. Try again.");
      void reload();
      setDraft(null);
    } finally {
      setBusy(false);
      setReplaceAsk(false);
    }
  }

  return (
    <Modal
      blur={false}
      wide
      labelledBy={titleId}
      onClose={onClose}
      title={
        <div className="pr-10">
          <p className="text-xs font-semibold uppercase tracking-wide text-muted">Reorder {order.id}</p>
          <h2 id={titleId} className="font-display text-xl font-extrabold">
            {quote?.vendorName || order.vendorName || "Your previous order"}
          </h2>
          <p className="mt-1 text-sm text-muted">Change quantities, remove items or add more from this cafeteria. Prices are today&apos;s.</p>
        </div>
      }
    >
      <div className="space-y-5 px-5 pb-5 pt-4 sm:px-7 sm:pb-6">
        {loading && !quote && (
          <div className="space-y-2" aria-busy="true">
            {Array.from({ length: 3 }).map((_, i) => (
              <div key={i} className="skeleton h-16 rounded-xl" />
            ))}
          </div>
        )}
        {loadError && !quote && (
          <div className="note-danger flex flex-wrap items-center justify-between gap-2 rounded-xl px-3 py-2 text-sm">
            <span>{loadError}</span>
            <Button size="sm" variant="outline" onClick={() => void reload()}>
              <RotateCcw aria-hidden className="h-4 w-4" /> Try again
            </Button>
          </div>
        )}
        {quote && (
          <>
            {quote.vendorRetired ? (
              <p className="note-warn rounded-xl px-3 py-2 text-sm">This cafeteria is no longer on J Eats, so this order can&apos;t be repeated.</p>
            ) : !quote.vendorOpen ? (
              <p className="note-warn rounded-xl px-3 py-2 text-sm">
                {quote.vendorName} isn&apos;t taking same-day orders right now. You can still add the food and choose Pre-order at checkout.
              </p>
            ) : null}

            <section aria-label="Items to reorder">
              {lines.length === 0 ? (
                <p className="rounded-xl border border-dashed border-border-strong px-4 py-6 text-center text-sm text-muted">
                  Nothing to reorder yet. Add food from {quote.vendorName} below.
                </p>
              ) : (
                <ul className="divide-y divide-border rounded-xl border border-border">
                  {lines.map((l) => {
                    const max = Math.max(1, l.maxQty - usedOf(l.itemId, l.key));
                    return (
                      <li key={l.key} className="flex flex-wrap items-center gap-3 p-3">
                        <span className="relative h-14 w-14 shrink-0 overflow-hidden rounded-lg bg-surface-2">
                          <SafeImage src={l.image} alt="" fill sizes="56px" className="object-cover" />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-sm font-semibold">{l.name}</span>
                          <span className="block text-xs text-muted">
                            {formatRs(l.unitPrice)} each{l.spice !== "medium" ? ` · ${l.spice}` : ""}
                            {l.notes ? ` · “${l.notes}”` : ""}
                          </span>
                        </span>
                        <QuantityStepper
                          value={l.quantity}
                          max={max}
                          onChange={(n) => edit(lines.map((x) => (x.key === l.key ? { ...x, quantity: n } : x)))}
                        />
                        <span className="num w-20 text-right text-sm font-semibold">{formatRs(l.unitPrice * l.quantity)}</span>
                        <button
                          type="button"
                          aria-label={`Remove ${l.name}`}
                          className="rounded-lg p-2 text-muted hover:bg-danger-soft hover:text-danger"
                          onClick={() => edit(lines.filter((x) => x.key !== l.key))}
                        >
                          <Trash2 aria-hidden className="h-4 w-4" />
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
              {(quote.lines.some((l) => l.status === "available" && l.unitPrice !== l.previousUnitPrice)) && (
                <p className="mt-2 text-xs text-muted">Some prices changed since your last order. Today&apos;s prices are shown.</p>
              )}
            </section>

            {unavailable.length > 0 && (
              <section aria-label="Items you can't reorder" className="rounded-xl border border-border bg-surface-2/50 p-3">
                <p className="mb-2 flex items-center gap-1.5 text-sm font-semibold">
                  <CircleAlert aria-hidden className="h-4 w-4 text-warn" /> Not available to reorder
                </p>
                <ul className="space-y-2">
                  {unavailable.map((l) => (
                    <li key={`${l.itemId}|${l.spice}|${l.notes}`} className="flex items-center gap-3 opacity-80">
                      <span className="relative h-10 w-10 shrink-0 overflow-hidden rounded-lg bg-surface-2 grayscale">
                        <SafeImage src={l.image} alt="" fill sizes="40px" className="object-cover" />
                      </span>
                      <span className="min-w-0 flex-1 text-sm">
                        <span className="block truncate font-medium line-through decoration-muted">{l.name}</span>
                        <span className="block text-xs text-muted">{l.reason}</span>
                      </span>
                      <Badge tone={l.status === "out_of_stock" ? "warn" : "muted"}>{STATUS_TEXT[l.status]}</Badge>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {!quote.vendorRetired && (
              <section aria-label={`More from ${quote.vendorName}`}>
                <Button size="sm" variant="outline" aria-expanded={showMenu} onClick={() => setShowMenu((v) => !v)}>
                  <Plus aria-hidden className="h-4 w-4" /> {showMenu ? "Hide menu" : `Add more from ${quote.vendorName}`}
                </Button>
                {showMenu &&
                  (extras.length === 0 ? (
                    <p className="mt-2 text-sm text-muted">Nothing else is available from this cafeteria right now.</p>
                  ) : (
                    <ul className="mt-3 grid gap-2 sm:grid-cols-2">
                      {extras.map((m) => (
                        <li key={m.id} className="flex items-center gap-3 rounded-xl border border-border p-2">
                          <span className="relative h-12 w-12 shrink-0 overflow-hidden rounded-lg bg-surface-2">
                            <SafeImage src={m.image} alt="" fill sizes="48px" className="object-cover" />
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-sm font-semibold">{m.name}</span>
                            <span className="block text-xs text-muted">{formatRs(m.price)} · {m.category}</span>
                          </span>
                          <Button size="sm" variant="soft" aria-label={`Add ${m.name}`} onClick={() => addExtra(m)}>
                            <Plus aria-hidden className="h-4 w-4" /> Add
                          </Button>
                        </li>
                      ))}
                    </ul>
                  ))}
              </section>
            )}

            {replaceAsk && (
              <div className="note-warn rounded-xl px-3 py-3 text-sm">
                <p>
                  Your cart has food from {cartVendor(cart)?.name ?? "another canteen"}. A cart holds one canteen, so adding this order replaces it.
                </p>
                <div className="mt-2 flex flex-wrap gap-2">
                  <Button size="sm" onClick={() => void addToCartNow(true)} disabled={busy}>Replace my cart</Button>
                  <Button size="sm" variant="ghost" onClick={() => setReplaceAsk(false)}>Keep my cart</Button>
                </div>
              </div>
            )}
            {error && <p role="alert" className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4">
              <div className="text-sm">
                <p className="font-semibold">
                  Subtotal <span className="num">{formatRs(subtotal)}</span>
                </p>
                <p className="text-xs text-muted">Delivery fee and discounts are worked out at checkout. Nothing is ordered yet.</p>
              </div>
              <div className="flex gap-2">
                <Button variant="ghost" onClick={onClose}>Cancel</Button>
                <Button onClick={() => void addToCartNow(false)} disabled={busy || !lines.length || quote.vendorRetired}>
                  <ShoppingBag aria-hidden className="h-4 w-4" />
                  {busy ? "Checking…" : `Add ${itemCount} to cart`}
                </Button>
              </div>
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
