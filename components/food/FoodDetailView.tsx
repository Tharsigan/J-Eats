"use client";

import { VendorCard } from "@/components/food/VendorCard";
import { FoodCard } from "@/components/food/FoodCard";
import { SpicePicker } from "@/components/food/SpicePicker";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { QuantityStepper } from "@/components/ui/QuantityStepper";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { StarRating } from "@/components/ui/StarRating";
import { TimeSlotPicker } from "@/components/ui/TimeSlotPicker";
import { currentSession } from "@/lib/api/client";
import { listFavourites, listRelated, listReviews, listSlots, listVendors, toggleFavourite } from "@/lib/api/menu";
import { useApi } from "@/lib/hooks/useApi";
import { ratingInfo } from "@/lib/rating";
import { useCartStore } from "@/lib/stores/cart";
import { useNotifyStore } from "@/lib/stores/notifications";
import type { Fulfillment, MenuItem, SpiceLevel } from "@/lib/types";
import { formatRs, timeAgo } from "@/lib/utils";
import { Bike, CheckCircle2, Clock, Heart, Leaf, ShieldCheck, Truck } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useState } from "react";

export function FoodDetailView({ item, backHref = "/explore" }: { item: MenuItem; backHref?: string }) {
  const rating = ratingInfo(item);
  const { data: vendors } = useApi(listVendors);
  const { data: related } = useApi(() => listRelated(item.id), [item.id]);
  const { data: reviews } = useApi(() => listReviews(item.id), [item.id]);
  const { data: slotData } = useApi(() => listSlots(), []);
  const { data: favourites } = useApi(listFavourites);
  const vendor = vendors?.find((v) => v.id === item.vendorId);
  const vendorName = (id: string) => vendors?.find((v) => v.id === id)?.name;
  const add = useCartStore((s) => s.add);
  const lines = useCartStore((s) => s.lines);
  const push = useNotifyStore((s) => s.push);

  const [spice, setSpice] = useState<SpiceLevel>("medium");
  const [notes, setNotes] = useState("");
  const [qty, setQty] = useState(1);
  const [fulfillment, setFulfillment] = useState<Fulfillment>("pickup");
  const [pickedSlot, setSlotId] = useState<string | null>(null);

  const slots = slotData ?? [];
  const slotId = pickedSlot ?? slots.find((s) => s.available)?.id ?? null;
  const loved = (favourites ?? []).includes(item.id);
  const inCart = lines.filter((l) => l.itemId === item.id).reduce((n, l) => n + l.quantity, 0);
  const limit = Math.max(0, Math.min(item.stock, item.maxPerOrder) - inCart);
  // The cafeteria's own switch blocks the cart. Past closing time the cart stays open for pre-orders.
  const vendorShut = vendor ? !(vendor.acceptingOrders ?? vendor.openNow) : false;
  const soldOut = item.stock === 0 || !item.available || vendorShut;
  const total = item.price * qty;

  async function toggleLoved() {
    if (!currentSession()) {
      push("Sign in to save favourites", "Log in as a customer to keep a favourites list.", "error");
      return;
    }
    const next = await toggleFavourite(item.id);
    push(next.includes(item.id) ? "Saved to favourites" : "Removed from favourites", item.name);
  }

  function addToCart() {
    if (qty > limit) {
      push("Quantity limit", limit ? `You can add ${limit} more ${item.name}.` : `Maximum ${item.name} already in your cart.`, "error");
      return;
    }
    const result = add({
      itemId: item.id,
      vendorId: item.vendorId,
      vendorName: vendor?.name,
      name: item.name,
      image: item.image,
      unitPrice: item.price,
      quantity: qty,
      spice,
      notes,
      fulfillment,
      slotId,
    });
    if (result !== "added") return;
    push("Added to cart", `${qty} × ${item.name}`);
    setQty(1);
  }

  return (
    <div className="space-y-12">
      <p className="text-sm text-muted">
        <Link href={backHref} className="hover:text-brand">
          ← Explore Food
        </Link>
        <span> / {item.category}</span>
      </p>

      <div className="grid gap-8 lg:grid-cols-[1.05fr_0.95fr]">
        <div>
          <div className="relative overflow-hidden rounded-2xl bg-surface-2 shadow-[var(--shadow)]">
            <div className="relative aspect-[4/3] w-full">
              <Image src={item.image} alt={item.name} fill sizes="(min-width: 1024px) 50vw, 100vw" className="object-cover" priority />
            </div>
            {item.favourite && (
              <span className="absolute left-4 top-4 rounded-md bg-white/95 px-2 py-0.5 text-xs font-semibold text-[#0f1d3a] shadow-sm">Campus favourite</span>
            )}
            <button
              type="button"
              onClick={() => void toggleLoved()}
              className="absolute right-4 top-4 flex h-10 w-10 items-center justify-center rounded-full bg-white/95 text-[#0f1d3a] shadow-sm transition-transform active:scale-95"
              aria-label={loved ? "Remove from favourites" : "Save to favourites"}
              aria-pressed={loved}
            >
              <Heart className={`h-5 w-5 ${loved ? "fill-[#e0453a] text-[#e0453a]" : ""}`} />
            </button>
          </div>
          {vendor && <VendorCard vendor={vendor} />}
          <p className="mt-4 flex items-start gap-2 text-sm text-muted">
            <Leaf className="mt-0.5 h-4 w-4 shrink-0 text-brand" />
            Prepared fresh on campus. Packed with care, delivered to your door.
          </p>
        </div>

        <div className="space-y-6">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-muted">{item.category}</p>
            <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl">{item.name}</h1>
            <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
              <StarRating value={item.rating} />
              <span className="font-semibold">{rating.value}</span>
              <span className="text-muted">({rating.note})</span>
              <a href="#reviews" className="text-brand hover:underline">
                See reviews
              </a>
            </div>
            <p className="mt-4 text-sm leading-relaxed text-muted">{item.description}</p>
            <p className="mt-5 text-3xl font-bold">{formatRs(item.price)}</p>
            <div className="mt-3 flex flex-wrap gap-4 text-sm text-muted">
              <span className="inline-flex items-center gap-1.5">
                <Clock className="h-4 w-4" />
                {item.prepMinutes[0]}–{item.prepMinutes[1]} min prep
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Truck className="h-4 w-4" />
                Delivery from {formatRs(item.deliveryFrom)}
              </span>
            </div>
          </div>

          <div>
            <p className="mb-2 text-sm font-semibold">Make it your kind of spicy</p>
            <SpicePicker value={spice} onChange={setSpice} />
          </div>

          <div>
            <div className="mb-2 flex items-center justify-between text-sm">
              <p className="font-semibold">Special instructions</p>
              <span className="text-muted">Optional</span>
            </div>
            <textarea
              value={notes}
              maxLength={500}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Anything we should know? e.g. no sambol, please"
              className="min-h-24 w-full rounded-2xl border border-border bg-surface-2/40 px-4 py-3 text-sm outline-none ring-brand/40 placeholder:text-muted focus:ring-2"
            />
            <p className="mt-1 text-xs text-muted">
              We&apos;ll share your note with the kitchen. {notes.length}/500 characters
            </p>
          </div>

          <div className="flex items-center justify-between">
            <div>
              <p className="text-sm font-semibold">Quantity (max {item.maxPerOrder})</p>
              <p className="text-xs text-muted">Max {item.maxPerOrder}</p>
            </div>
            <QuantityStepper value={qty} max={Math.max(1, limit)} onChange={setQty} />
          </div>

          <Button size="lg" className="w-full" onClick={addToCart} disabled={soldOut || limit === 0}>
            {soldOut
              ? vendor && vendorShut
                ? `${vendor.name} is closed`
                : "Sold out"
              : limit === 0
                ? "Maximum already in cart"
                : `Add to Cart · ${formatRs(total)}`}
          </Button>
          {inCart > 0 && (
            <p className="text-center text-xs text-muted">
              {inCart} already in your cart ·{" "}
              <Link href="/customer/pre-orders" className="font-semibold text-brand">
                Go to checkout →
              </Link>
            </p>
          )}
          <p className="flex items-center justify-center gap-2 text-xs text-muted">
            <ShieldCheck className="h-4 w-4" />
            Secure online payments. Live order tracking.
          </p>

          <div className="space-y-4">
            <p className="text-sm font-semibold">
              Live availability · {item.stock} available
              <span className="ml-2 text-xs font-normal text-muted">
                Max {item.maxPerOrder} per order
              </span>
            </p>
            <SegmentedControl
              value={fulfillment}
              onChange={setFulfillment}
              options={[
                {
                  value: "pickup",
                  label: (
                    <span className="flex items-center gap-2">
                      <CheckCircle2 className="h-4 w-4 text-brand" />
                      Pickup
                      <span className="block text-xs font-normal text-muted">Collect at {vendor?.name ?? "the counter"}</span>
                    </span>
                  ),
                },
                {
                  value: "delivery",
                  label: (
                    <span className="flex items-center gap-2">
                      <Bike className="h-4 w-4" />
                      Delivery
                      <span className="block text-xs font-normal text-muted">
                        Rider fee from Rs. 10, paid in cash
                      </span>
                    </span>
                  ),
                },
              ]}
            />
            <div>
              <p className="mb-2 text-sm font-semibold">Choose a time slot</p>
              <TimeSlotPicker slots={slots} value={slotId} onChange={setSlotId} />
              <p className="mt-2 text-xs text-muted">
                Pickup slots are shown for today. Delivery slots may vary by campus location.
              </p>
            </div>
          </div>

          <p className="text-xs text-muted">Allergen note: {item.allergens}</p>
        </div>
      </div>

      <section id="reviews" className="scroll-mt-24">
        <h2 className="text-2xl font-bold">Good food. Good reviews.</h2>
        <p className="mt-1 text-sm text-muted">
          {rating.rated ? `${rating.value} out of 5 · ` : ""}
          {item.reviewCount > 0 ? `from ${item.reviewCount} campus foodies` : rating.note}
        </p>
        <div className="mt-6 grid gap-4 md:grid-cols-2">
          {(reviews ?? []).length === 0 && (
            <p className="text-sm text-muted">No reviews yet. Order it and be the first to rate it.</p>
          )}
          {(reviews ?? []).map((r) => (
            <Card key={r.id}>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="font-semibold">{r.author}</p>
                  <StarRating value={r.rating} />
                </div>
                <span className="text-xs text-muted">{r.createdAt ? timeAgo(r.createdAt) : `${r.daysAgo} days ago`}</span>
              </div>
              <p className="mt-3 text-sm text-muted">{r.body}</p>
              {r.verified && (
                <p className="mt-3 inline-flex items-center gap-1 text-xs text-brand">
                  <CheckCircle2 className="h-3.5 w-3.5" /> Verified order
                </p>
              )}
            </Card>
          ))}
        </div>
      </section>

      <section>
        <h2 className="text-2xl font-bold">Keep the cravings going</h2>
        <p className="mt-1 text-sm text-muted">A few more student favourites worth a look.</p>
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {(related ?? []).map((m) => (
            <FoodCard
              key={m.id}
              item={m}
              href={`${backHref.startsWith("/customer") ? "/customer/food" : "/food"}/${m.id}`}
              vendorName={vendorName(m.vendorId)}
              onAdd={() => {
                const result = add({
                  itemId: m.id,
                  vendorId: m.vendorId,
                  vendorName: vendorName(m.vendorId),
                  name: m.name,
                  image: m.image,
                  unitPrice: m.price,
                  quantity: 1,
                  spice: "medium",
                  notes: "",
                  fulfillment: "pickup",
                  slotId: null,
                });
                if (result === "added") push("Added to cart", `1 × ${m.name}`);
              }}
            />
          ))}
        </div>
      </section>
    </div>
  );
}
