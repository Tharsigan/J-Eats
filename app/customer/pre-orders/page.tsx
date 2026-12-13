"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button, buttonClass } from "@/components/ui/Button";
import { EmptyState, Panel } from "@/components/ui/Panel";
import { SafeImage } from "@/components/ui/SafeImage";
import { ArrowRight, Banknote, Bike, CalendarClock, Clock, CreditCard, ShieldCheck, ShoppingBag, Store, Trash2, Wallet } from "lucide-react";
import { QuantityStepper } from "@/components/ui/QuantityStepper";
import { getSettings } from "@/lib/api/admin";
import { PAYMENTS_UNAVAILABLE, paymentMode } from "@/lib/api/client";
import { dietClashes, getPreferences, listAddresses } from "@/lib/api/customer";
import { listLocations, LOCATIONS_POLL_MS } from "@/lib/api/locations";
import { listMenu, listSlots, listVendors } from "@/lib/api/menu";
import { checkPromo, listMyOrders, placeOrder } from "@/lib/api/orders";
import { liveOrderBlock, mixedCartMessage } from "@/lib/orderRules";
import { trackingAvailable } from "@/lib/api/tracking";
import { LocationPicker, type PickedLocation } from "@/components/tracking/LocationPicker";
import { getPaymentConfig, getWallet } from "@/lib/api/wallet";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { cartTotal, useCartStore } from "@/lib/stores/cart";
import { useNotifyStore } from "@/lib/stores/notifications";
import type { Fulfillment, PaymentMethod } from "@/lib/types";
import { slotOutsideHours } from "@/lib/hours";
import { formatRs } from "@/lib/utils";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMounted } from "@/lib/hooks/useMounted";
import { payBy } from "@/lib/settlement";
import { DIRECT_PAY_LEAD_MINUTES, SLOT_LEAD_MINUTES } from "@/lib/orderTiming";
import { useEffect, useMemo, useRef, useState } from "react";

function isoDay(offset: number) {
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function dayLabel(offset: number) {
  if (offset === 0) return "Today";
  if (offset === 1) return "Tomorrow";
  const d = new Date();
  d.setDate(d.getDate() + offset);
  return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
}

export default function CheckoutPage() {
  const router = useRouter();
  const lines = useCartStore((s) => s.lines);
  const setQty = useCartStore((s) => s.setQty);
  const remove = useCartStore((s) => s.remove);
  const clear = useCartStore((s) => s.clear);
  const toast = useNotifyStore((s) => s.push);
  const { data: menu } = useApi(listMenu);
  const { data: vendors } = useApi(listVendors);
  const { data: wallet } = useApi(getWallet);
  const { data: settings, reload: reloadSettings } = useApi(getSettings);
  const { data: payConfig } = useApi(getPaymentConfig);
  const pay = paymentMode(payConfig);
  const cardOk = pay !== "unavailable";
  const { data: pickupPoints } = useApi(() => listLocations("pickup"), [], LOCATIONS_POLL_MS);
  const { data: addresses } = useApi(listAddresses, [], LOCATIONS_POLL_MS);
  const { data: prefs } = useApi(getPreferences, [], LOCATIONS_POLL_MS);
  const { data: myOrders } = useApi(listMyOrders, [], 30_000);

  const [fulfillment, setFulfillment] = useState<Fulfillment | "preorder">("delivery");
  const [dayOffset, setDayOffset] = useState(0);
  const [preFulfil, setPreFulfil] = useState<Fulfillment>("pickup");
  const [slot, setSlot] = useState<string | null>(null);
  const [method, setMethod] = useState<PaymentMethod>("wallet");
  const [destinationDraft, setDestination] = useState<string | null>(null);
  const [picked, setPicked] = useState<PickedLocation | null>(null);
  const [dropNote, setDropNote] = useState("");
  const lastAuto = useRef<string | null>(null);
  // null: use the default saved address (if any); "": typed by hand.
  const [addressChoice, setAddressChoice] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const mounted = useMounted();
  const [promoDraft, setPromoInput] = useState<string | null>(null);
  const [promo, setPromo] = useState<{ code: string; discount: number; description: string } | null>(null);
  const [promoError, setPromoError] = useState("");
  const { busy, error, run, setError } = useAction();

  // A code saved from the landing page ("Use firstbite") pre-fills the promo field.
  let savedPromo = "";
  if (mounted) {
    try {
      savedPromo = sessionStorage.getItem("jeats-promo") ?? "";
    } catch {
      // storage unavailable
    }
  }
  const promoInput = promoDraft ?? savedPromo;

  const defaultAddress = addresses?.find((a) => a.isDefault);
  const addressId = addressChoice ?? defaultAddress?.id ?? "";
  const savedAddress = addresses?.find((a) => a.id === addressId);
  const destination =
    destinationDraft ?? (savedAddress ? `${savedAddress.destination}${savedAddress.note ? ` · ${savedAddress.note}` : ""}` : "Library pickup zone");

  const preorder = fulfillment === "preorder";
  const mode: Fulfillment = preorder ? preFulfil : (fulfillment as Fulfillment);
  const effectiveDay = preorder ? Math.max(1, dayOffset) : 0;
  const { data: rawSlots } = useApi(() => listSlots(isoDay(effectiveDay)), [effectiveDay]);

  const cart = useMemo(() => (mounted ? lines : []), [mounted, lines]);
  // A slot outside any cart cafeteria's opening hours (6:00 AM to 8:00 PM at most) can't be booked.
  const slots = useMemo(() => {
    const cartVendors = (vendors ?? []).filter((v) =>
      cart.some((l) => menu?.find((m) => m.id === l.itemId)?.vendorId === v.id),
    );
    return rawSlots?.map((s) => {
      const shut = s.available ? cartVendors.find((v) => slotOutsideHours(v, s.id)) : undefined;
      return shut ? { ...s, available: false, hint: `${shut.name} closed` } : s;
    });
  }, [rawSlots, vendors, menu, cart]);
  const selectedSlot = slot && slots?.find((s) => s.id === slot && s.available) ? slot : (slots?.find((s) => s.available)?.id ?? null);
  const vendorIds = new Set(cart.map((l) => menu?.find((m) => m.id === l.itemId)?.vendorId).filter(Boolean));
  // Rider fee (11 Dec 2026): paid to the rider in cash, one per cafeteria; never part of what you pay here.
  const fee = mode === "delivery" ? (settings?.myRiderFee ?? 20) : 0;
  const subtotal = cartTotal(cart);
  const fees = fee * Math.max(1, vendorIds.size);
  const discount = promo?.discount ?? 0;
  const total = Math.max(0, subtotal - discount);
  const promoLines = useMemo(() => cart.map((l) => ({ itemId: l.itemId, quantity: l.quantity })), [cart]);

  // Re-validate an applied promo whenever the cart or fulfilment changes.
  useEffect(() => {
    if (!promo) return;
    checkPromo(promo.code, promoLines)
      .then((r) => {
        if (r.discount !== promo.discount) setPromo(r.code ? { code: r.code, discount: r.discount, description: r.description } : null);
      })
      .catch((e: Error) => {
        setPromo(null);
        setPromoError(e.message);
      });
  }, [promoLines, promo]);

  async function applyPromo() {
    setPromoError("");
    try {
      const r = await checkPromo(promoInput, promoLines);
      setPromo(r.code ? { code: r.code, discount: r.discount, description: r.description } : null);
    } catch (e) {
      setPromo(null);
      setPromoError(e instanceof Error ? e.message : "Promo code not valid.");
    }
  }
  // Spendable now: the balance minus rider fees already set aside for other deliveries.
  const balance = wallet?.available ?? wallet?.balance ?? 0;
  // Only cafeteria-prepaid (cash) delivery needs the rider fee guaranteed by the wallet (decision D4).
  const guarantee = method === "cash" && mode === "delivery" ? fees : 0;
  const needFromWallet = (method === "wallet" ? total : 0) + guarantee;
  const cutoff = settings?.cashCutoffHour ?? 11;
  // Cash delivery: the rider never carries food money. The food is paid at the cafeteria counter
  // and confirmed there DIRECT_PAY_LEAD_MINUTES before the slot; the order itself must be placed
  // SLOT_LEAD_MINUTES before it (one cafeteria per order). The API enforces both.
  const counterBy = mode === "delivery" && selectedSlot
    ? payBy({ slot: selectedSlot, scheduledFor: isoDay(effectiveDay), preOrder: preorder })
    : undefined;
  const cashOk = mode === "delivery"
    ? cardOk && vendorIds.size <= 1 && !!counterBy &&
      counterBy.getTime() - new Date().getTime() >= (SLOT_LEAD_MINUTES - DIRECT_PAY_LEAD_MINUTES) * 60_000
    : preorder || new Date().getHours() < cutoff;
  const cashClosedReason = mode === "delivery"
    ? !cardOk
      ? "Pay-at-the-cafeteria delivery opens once wallet top-ups are switched on. Pay from your wallet, or choose pickup."
      : vendorIds.size > 1
      ? "Pay-at-the-cafeteria delivery works for one cafeteria at a time. Pay online, or order from each cafeteria separately."
      : `To pay at the cafeteria for a delivery, choose a slot at least ${SLOT_LEAD_MINUTES} minutes away: the cafeteria must confirm your payment ${DIRECT_PAY_LEAD_MINUTES} minutes before it.`
    : `Cash isn't available now: cash orders close at ${cutoff}:00 for same-day orders. Pay with ${
        cardOk ? "card or your wallet" : "your wallet"
      }, or choose Pre-order to pay cash for a later day.`;

  // One canteen per cart, and at most two live orders (lib/orderRules.ts; the API checks the same).
  const vendorList = [...vendorIds].map((id) => vendors?.find((v) => v.id === id)?.name ?? "another canteen");
  const mixedCart = vendorIds.size > 1 ? mixedCartMessage(vendorList[0], vendorList[1]) : null;
  const cartVendorId = [...vendorIds][0] as string | undefined;
  const counterVendor = vendors?.find((v) => v.id === cartVendorId); // where a pay-at-the-counter customer pays
  const liveBlock = myOrders
    ? liveOrderBlock(myOrders, cartVendorId, vendorList[0] ?? "this canteen", !preorder || effectiveDay === 0)
    : null;

  const problems = useMemo(
    () =>
      cart
        .map((l) => {
          const item = menu?.find((m) => m.id === l.itemId);
          const vendor = vendors?.find((v) => v.id === item?.vendorId);
          if (!item || !item.available) return { id: l.id, msg: `${l.name} is no longer on the menu. Remove it to continue.` };
          if (vendor && !(vendor.acceptingOrders ?? vendor.openNow)) {
            return { id: l.id, msg: `${vendor.name} is closed. Remove ${l.name} or try later.` };
          }
          if (vendor && vendor.closedForToday && (!preorder || effectiveDay === 0)) {
            return { id: l.id, msg: `${vendor.name} closed at ${vendor.closesAt} today. Choose Pre-order to schedule ${l.name} for another day.` };
          }
          if (item.stock < l.quantity) {
            return {
              id: l.id,
              msg: `${l.name} now has only ${item.stock} available. Your quantity of ${l.quantity} needs a fix.`,
              fix: item.stock,
            };
          }
          return null;
        })
        .filter((p): p is { id: string; msg: string; fix?: number } => Boolean(p)),
    [cart, menu, vendors, preorder, effectiveDay],
  );

  const dietWarnings = useMemo(() => {
    const seen = new Set<string>();
    return cart
      .map((l) => {
        if (seen.has(l.itemId)) return null;
        seen.add(l.itemId);
        const missing = dietClashes(menu?.find((m) => m.id === l.itemId), prefs?.dietTags ?? [], prefs?.options);
        return missing.length ? `${l.name} is not ${missing.join(", ").toLowerCase()}.` : null;
      })
      .filter((w): w is string => Boolean(w));
  }, [cart, menu, prefs]);

  async function place() {
    if (!cart.length) {
      setError("Add items to cart first.");
      return;
    }
    if (mixedCart) {
      setError(mixedCart);
      return;
    }
    if (liveBlock) {
      setError(liveBlock);
      return;
    }
    if (problems.length) {
      setError("Fix the highlighted cart items before paying.");
      return;
    }
    if (!selectedSlot) {
      setError("Choose an available time slot.");
      return;
    }
    if (method === "cash" && !cashOk) {
      setError(cashClosedReason);
      return;
    }
    if (method === "card" && !cardOk) {
      setError(PAYMENTS_UNAVAILABLE);
      return;
    }
    const result = await run("place", () =>
      placeOrder({
        lines: cart,
        fulfillment: mode,
        payment: method,
        destination: mode === "delivery" ? destination : "",
        slot: selectedSlot,
        notes: note,
        preOrder: preorder,
        scheduledFor: isoDay(effectiveDay),
        promoCode: promo?.code,
        addressId: mode === "delivery" && savedAddress && destinationDraft === null ? savedAddress.id : undefined,
        dropLocationId: mode === "delivery" ? picked?.choice.dropLocationId : undefined,
        dropPin: mode === "delivery" ? picked?.choice.dropPin : undefined,
        dropNote: mode === "delivery" && picked && dropNote.trim() ? dropNote.trim() : undefined,
        // The fee shown here: if an admin changed the rates or the rain switch meanwhile, the order is refused.
        expectedFee: mode === "delivery" && settings?.myRiderFee !== undefined ? fee : undefined,
      }),
    );
    if (!result && mode === "delivery") void reloadSettings(); // show the current fee after a refusal
    if (result) {
      clear();
      try {
        sessionStorage.removeItem("jeats-promo");
      } catch {
        // ignore
      }
      toast("Order placed", `${result.orders.map((o) => o.id).join(", ")} · ${formatRs(result.total)}`);
      router.push(`/customer/track?id=${result.orders[0].id}`);
    }
  }

  return (
    <div>
      <PageIntro
        crumb="Customer / Shopping Cart & Checkout"
        title="One step closer to lunch."
        subtitle={`Review your meal, choose fulfilment and ${pay === "payhere" || pay === "unavailable" ? "pay" : "confirm a test checkout (no money is charged)"}.`}
      />
      {settings && !settings.orderingOpen && (
        <p className="note-warn mb-4 rounded-xl px-3 py-2 text-sm">
          Ordering is paused by campus operations. You can still build your cart.
        </p>
      )}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)]">
        <div className="min-w-0 space-y-6">
          <Panel
            title={<StepTitle n={1}>Your cart · {cart.reduce((n, l) => n + l.quantity, 0)} items</StepTitle>}
            actions={
              cart.length > 0 ? (
                <Button size="sm" variant="ghost" onClick={clear}>
                  <Trash2 aria-hidden className="h-4 w-4" /> Clear cart
                </Button>
              ) : undefined
            }
          >
            {cart.length === 0 ? (
              <EmptyState
                icon={ShoppingBag}
                title="Your cart is empty"
                action={
                  <Link href="/customer/explore" className={buttonClass({ size: "sm" })}>
                    Explore food <ArrowRight aria-hidden className="h-4 w-4" />
                  </Link>
                }
              >
                Add a meal from any campus canteen to get started.
              </EmptyState>
            ) : (
              cart.map((l) => {
                const item = menu?.find((m) => m.id === l.itemId);
                const vendor = vendors?.find((v) => v.id === item?.vendorId);
                const problem = problems.find((p) => p.id === l.id);
                return (
                  <div key={l.id} className="border-t border-border py-4 first:border-t-0 first:pt-0">
                    <div className="flex gap-4">
                      <div className="relative h-20 w-20 shrink-0 overflow-hidden rounded-xl bg-surface-2">
                        <SafeImage src={l.image} alt="" fill sizes="80px" className="object-cover" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="font-display font-bold">{l.name}</p>
                        <p className="text-sm text-muted">
                          {vendor?.name ? `${vendor.name} · ` : ""}
                          {l.spice} spice · {l.quantity} × {formatRs(l.unitPrice)}
                        </p>
                        {l.notes && <p className="text-xs text-muted">Note: {l.notes}</p>}
                      </div>
                      <p className="num font-display font-bold">{formatRs(l.unitPrice * l.quantity)}</p>
                    </div>
                    <div className="mt-3 flex flex-wrap items-center gap-2 sm:pl-24">
                      <QuantityStepper
                        value={l.quantity}
                        max={Math.max(1, Math.min(item?.stock ?? 8, item?.maxPerOrder ?? 8))}
                        onChange={(n) => setQty(l.id, n)}
                      />
                      <Button size="sm" variant="ghost" className="text-muted hover:!text-danger" onClick={() => remove(l.id)}>
                        <Trash2 aria-hidden className="h-4 w-4" /> Remove
                      </Button>
                    </div>
                    {problem && (
                      <p className="note-warn mt-3 flex flex-wrap items-center justify-between gap-2 rounded-xl px-3 py-2 text-sm">
                        {problem.msg}
                        {problem.fix ? (
                          <Button size="sm" variant="outline" onClick={() => setQty(l.id, problem.fix!)}>
                            Set to {problem.fix}
                          </Button>
                        ) : null}
                      </p>
                    )}
                  </div>
                );
              })
            )}
            {cart.length > 0 && (
              <p className="flex items-baseline justify-between border-t border-border pt-4 text-sm font-semibold">
                <span className="text-muted">Meal subtotal</span>
                <span className="num font-display text-base">{formatRs(subtotal)}</span>
              </p>
            )}
            {mixedCart && <p className="note-warn mt-3 rounded-xl px-3 py-2 text-sm">{mixedCart} Remove the items from one of them to continue.</p>}
            {liveBlock && cart.length > 0 && (
              <p className="note-warn mt-3 rounded-xl px-3 py-2 text-sm">
                {liveBlock}{" "}
                <Link href="/customer/orders" className="font-semibold underline">
                  See my orders
                </Link>
              </p>
            )}
          </Panel>
          <Panel title={<StepTitle n={2}>How would you like your food?</StepTitle>}>
            <div role="radiogroup" aria-label="Fulfilment" className="grid gap-2 sm:grid-cols-3">
              {(["delivery", "pickup", "preorder"] as const).map((f) => {
                const Icon = f === "delivery" ? Bike : f === "pickup" ? Store : CalendarClock;
                const on = fulfillment === f;
                return (
                  <button
                    key={f}
                    type="button"
                    role="radio"
                    aria-checked={on}
                    onClick={() => {
                      setFulfillment(f);
                      setSlot(null);
                      if (f === "preorder" && dayOffset === 0) setDayOffset(1);
                    }}
                    className={`flex items-center gap-3 rounded-xl border p-3 text-left transition-colors ${on ? "border-brand bg-brand-soft shadow-[0_0_0_1px_var(--brand)_inset]" : "border-border bg-surface hover:border-border-strong"}`}
                  >
                    <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-lg ${on ? "bg-brand text-on-brand" : "bg-surface-2 text-muted"}`}>
                      <Icon aria-hidden className="h-[18px] w-[18px]" />
                    </span>
                    <span className="min-w-0">
                      <span className="block text-sm font-bold">{f === "preorder" ? "Pre-order" : f[0].toUpperCase() + f.slice(1)}</span>
                      <span className="block text-xs text-muted">{f === "delivery" ? "A campus rider brings it" : f === "pickup" ? "Collect at the counter" : "Schedule another day"}</span>
                    </span>
                  </button>
                );
              })}
            </div>
            {preorder && (
              <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
                <span className="font-semibold">Pre-order as</span>
                {(["pickup", "delivery"] as const).map((f) => (
                  <Button key={f} size="sm" variant={preFulfil === f ? "soft" : "outline"} onClick={() => setPreFulfil(f)}>
                    {f === "pickup" ? "Pickup" : "Delivery"}
                  </Button>
                ))}
              </div>
            )}
            {mode === "delivery" && (addresses ?? []).length > 0 && (
              <label className="mt-4 block text-sm font-semibold">
                Saved address
                <select
                  className="field mt-1"
                  value={addressId}
                  onChange={(e) => {
                    setAddressChoice(e.target.value);
                    setDestination(e.target.value ? null : "");
                  }}
                >
                  {(addresses ?? []).map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.label} · {a.destination}
                    </option>
                  ))}
                  <option value="">Type a destination instead</option>
                </select>
              </label>
            )}
            {mode === "delivery" && trackingAvailable() && (
              <div className="mt-4 space-y-2">
                <p className="text-sm font-semibold">Delivery spot</p>
                <LocationPicker
                  onChange={(p) => {
                    setPicked(p);
                    // Fill the destination with the place name unless the customer typed their own.
                    if (p && (destinationDraft === null || destinationDraft === lastAuto.current)) {
                      lastAuto.current = p.choice.destination ?? p.resolved.name;
                      setDestination(lastAuto.current);
                      setAddressChoice("");
                    }
                  }}
                />
                {picked && (
                  <label className="block text-sm font-semibold">
                    Note for the rider <span className="font-normal text-muted">(optional)</span>
                    <input className="field mt-1" maxLength={120} placeholder="e.g. blue door, 2nd floor" value={dropNote} onChange={(e) => setDropNote(e.target.value)} />
                  </label>
                )}
              </div>
            )}
            {mode === "delivery" ? (
              <label className="mt-4 block text-sm font-semibold">
                {trackingAvailable() ? "Place name for the rider" : "Destination"}
                <input
                  className="field mt-1"
                  value={destination}
                  list="campus-destinations"
                  onChange={(e) => {
                    setDestination(e.target.value);
                    setAddressChoice("");
                  }}
                />
                <datalist id="campus-destinations">
                  {(pickupPoints ?? []).map((p) => (
                    <option key={p.id} value={p.name} />
                  ))}
                </datalist>
              </label>
            ) : (
              <p className="mt-4 text-sm text-muted">
                Pickup at the vendor counter{vendorIds.size === 1 && vendors ? ` · ${vendors.find((v) => vendorIds.has(v.id))?.name}` : ""}.
              </p>
            )}
            {preorder && (
              <>
                <p className="mt-4 text-sm font-semibold">Pre-order day</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {[1, 2, 3].map((d) => (
                    <Button
                      key={d}
                      size="sm"
                      variant={effectiveDay === d ? "primary" : "outline"}
                      onClick={() => {
                        setDayOffset(d);
                        setSlot(null);
                      }}
                    >
                      {dayLabel(d)}
                    </Button>
                  ))}
                </div>
              </>
            )}
            <p className="mt-5 flex items-center gap-2 text-sm font-semibold"><Clock aria-hidden className="h-4 w-4 text-brand" />Time slot · {dayLabel(effectiveDay)}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {(slots ?? []).map((s) => (
                <Button
                  key={s.id}
                  size="sm"
                  disabled={!s.available}
                  variant={selectedSlot === s.id ? "primary" : "outline"}
                  onClick={() => setSlot(s.id)}
                >
                  {s.label} · {selectedSlot === s.id ? "Selected" : s.hint}
                </Button>
              ))}
            </div>
            {slots && !slots.some((s) => s.available) && (
              <p className="mt-2 text-xs text-muted">No slots left today — choose Pre-order to schedule for another day.</p>
            )}
            <label className="mt-4 block text-sm font-semibold">
              Order note · optional
              <input className="field mt-1" placeholder="No sambol, please." value={note} onChange={(e) => setNote(e.target.value)} />
            </label>
          </Panel>
        </div>
        <div className="min-w-0 space-y-6 lg:sticky lg:top-36">
          <section className="panel overflow-hidden">
            <div className="h-1 bg-brand" aria-hidden />
            <div className="p-5">
            <h2 className="flex items-center gap-2 font-display text-lg font-bold"><StepBadge n={3} />Order summary</h2>
            <p className="mt-2 text-sm text-muted">
              {cart.reduce((n, l) => n + l.quantity, 0)} × meals
              {discount > 0 ? ` · Promo −${formatRs(discount)}` : ""}
            </p>
            {mode === "delivery" && (
              <div className="note-warn mt-3 rounded-xl px-3 py-2 text-sm">
                <p className="font-semibold">
                  Rider fee: {formatRs(fee)}
                  {vendorIds.size > 1 ? ` × ${vendorIds.size} cafeterias = ${formatRs(fees)}` : ""}, paid to the rider in cash
                </p>
                <p className="mt-1 text-xs">
                  {settings?.myRiderFeeParts && settings.myRiderFeeParts.rainSurcharge > 0
                    ? `Rainy-day rate: ${formatRs(settings.myRiderFeeParts.normal)} + ${formatRs(settings.myRiderFeeParts.rainSurcharge)} rain. `
                    : settings?.weatherMode === "rainy"
                      ? "Rainy-day rate. "
                      : ""}
                  It is not part of the total below, and J Eats
                  takes nothing from it.
                  {method === "cash"
                    ? ` Paying at the cafeteria counter: your wallet must keep ${formatRs(fees)} free until 24 hours after delivery; if you don't pay the rider, J Eats can move it from your wallet to the rider.`
                    : ""}
                </p>
              </div>
            )}
            <div className="mt-4 flex gap-2">
              <input
                aria-label="Cafeteria promo code"
                className="field h-9"
                placeholder="Cafeteria promo code"
                value={promoInput}
                onChange={(e) => setPromoInput(e.target.value.toUpperCase())}
              />
              {promo ? (
                <Button size="sm" variant="outline" onClick={() => { setPromo(null); setPromoInput(""); }}>
                  Remove
                </Button>
              ) : (
                <Button size="sm" variant="soft" onClick={() => void applyPromo()} disabled={!promoInput.trim() || !cart.length}>
                  Apply
                </Button>
              )}
            </div>
            {promo && <p className="mt-2 text-xs text-brand">{promo.code} applied · {promo.description}</p>}
            {promoError && <p className="mt-2 text-xs text-danger">{promoError}</p>}
            <p className="mt-5 flex items-baseline justify-between gap-3 border-t border-dashed border-border-strong pt-4">
              <span className="text-sm font-semibold text-muted">Total</span>
              <span className="num font-display text-[1.75rem] font-bold leading-none">{formatRs(total)}</span>
            </p>
            <p className="mt-5 text-xs font-semibold uppercase tracking-[0.08em] text-subtle">Payment</p>
            <div className="mt-2 flex flex-wrap gap-2">
              <Button size="sm" variant={method === "wallet" ? "soft" : "outline"} onClick={() => setMethod("wallet")}>
                <Wallet aria-hidden className="h-4 w-4" /> Wallet
              </Button>
              <Button
                size="sm"
                variant={method === "card" ? "soft" : "outline"}
                onClick={() => setMethod("card")}
                disabled={!cardOk}
                title={cardOk ? "" : PAYMENTS_UNAVAILABLE}
              >
                <CreditCard aria-hidden className="h-4 w-4" /> Secure card {cardOk ? "" : "· not available yet"}
              </Button>
              <Button
                size="sm"
                variant={method === "cash" ? "soft" : "outline"}
                onClick={() => setMethod("cash")}
                disabled={!cashOk}
                title={cashOk ? "" : cashClosedReason}
              >
                <Banknote aria-hidden className="h-4 w-4" />
                {mode === "delivery" ? "Cash on Delivery · pay at the cafeteria counter" : `Cash ${cashOk ? "" : `· closed after ${cutoff}:00`}`}
              </Button>
            </div>
            {!cashOk && <p className="mt-2 text-xs text-muted">{cashClosedReason}</p>}
            {method === "cash" && mode === "delivery" && cashOk && counterBy && (
              <p className="note-warn mt-2 rounded-xl px-3 py-2 text-xs">
                Pay {formatRs(total)} for the food at{" "}
                {counterVendor?.name ?? "the cafeteria"}&apos;s counter{counterVendor?.location ? ` (${counterVendor.location})` : ""} by{" "}
                {counterBy.toLocaleString("en-GB", { hour: "numeric", minute: "2-digit", day: "numeric", month: "short" })},{" "}
                {DIRECT_PAY_LEAD_MINUTES} minutes before your slot. Staff confirm it in J Eats; if they haven&apos;t by then, the
                order is cancelled. The kitchen starts preparing only after your payment is confirmed. The rider collects only
                the delivery fee.
              </p>
            )}
            <Badge tone="soft" className="mt-3">
              {method === "wallet" ? "Wallet selected" : method === "card" ? (pay === "payhere" ? "Card · PayHere secure page" : pay === "unavailable" ? "Card · not available yet" : "Card · test payment, no charge") : mode === "delivery" ? "Food paid at the cafeteria counter, before delivery" : "Cash on pickup"}
            </Badge>
            {(method === "wallet" || guarantee > 0) && (
              <>
                <p className="mt-3 text-sm">
                  Wallet free to use: {formatRs(balance)}
                  {wallet?.riderFeeHeld ? ` (${formatRs(wallet.riderFeeHeld)} set aside for rider fees)` : ""}
                </p>
                <p className={`text-sm font-semibold ${balance < needFromWallet ? "text-danger" : ""}`}>
                  {method === "wallet" ? `After paying ${formatRs(total)}` : "Free"}
                  {guarantee > 0 ? ` and setting aside ${formatRs(guarantee)}` : ""}: {formatRs(balance - needFromWallet)}
                </p>
                {balance < needFromWallet && (
                  <Link href="/customer/wallet" className="mt-1 inline-block text-sm font-semibold text-brand">
                    Top up wallet →
                  </Link>
                )}
              </>
            )}
            {dietWarnings.length > 0 && (
              <div className="note-warn mt-3 rounded-xl px-3 py-2 text-sm">
                <p className="font-semibold">Doesn&apos;t match your dietary preferences</p>
                {dietWarnings.map((w) => (
                  <p key={w}>{w}</p>
                ))}
                <p className="mt-1 text-xs">You can still order. Change preferences on your profile.</p>
              </div>
            )}
            <Button size="lg" className="mt-5 w-full" onClick={() => void place()} disabled={busy === "place" || !cart.length || !slots || !menu || !wallet}>
              {busy === "place" ? "Placing order…" : `Confirm & pay ${formatRs(total)}`}
            </Button>
            <p className="mt-2 text-xs text-muted">
              {pay === "demo"
                ? "Demo checkout. Stock is reserved in the mock database; no real payment is taken."
                : pay === "payhere"
                  ? "Card payments continue on PayHere's secure page. J Eats never sees your card details."
                  : pay === "unavailable"
                    ? PAYMENTS_UNAVAILABLE
                    : "Test payments: card orders are approved without charging anyone. Your order, wallet and stock are saved."}
            </p>
            {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
            </div>
          </section>
          {pay === "demo" && (
          <Panel title="Hosted secure sandbox" icon={ShieldCheck} actions={<Badge tone="warn">Provider not connected</Badge>}>
            <p className="text-sm text-muted">
              {method === "card"
                ? "Card payments are approved instantly by the demo gateway. J Eats never stores raw card details."
                : "Empty provider-managed fields. J Eats does not store raw card details. No payment will be processed."}
            </p>
            <input className="field mt-3" placeholder="Hosted field unavailable" disabled />
            <div className="mt-2 grid grid-cols-2 gap-2">
              <input className="field" placeholder="Expiry" disabled />
              <input className="field" placeholder="Security code" disabled />
            </div>
            <Button className="mt-3" variant="outline" disabled>
              Pay with provider
            </Button>
          </Panel>
          )}
        </div>
      </div>
    </div>
  );
}

function StepBadge({ n }: { n: number }) {
  return <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-navy text-[11px] font-bold text-on-navy dark:bg-blue-soft dark:text-blue">{n}</span>;
}

function StepTitle({ n, children }: { n: number; children: React.ReactNode }) {
  return (
    <span className="flex items-center gap-2">
      <StepBadge n={n} />
      {children}
    </span>
  );
}
