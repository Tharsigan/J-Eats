"use client";

import { Button } from "@/components/ui/Button";
import { listVendors } from "@/lib/api/menu";
import { useApi } from "@/lib/hooks/useApi";
import { useCartStore } from "@/lib/stores/cart";
import { useNotifyStore } from "@/lib/stores/notifications";
import { Store } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";

/**
 * A cart holds one canteen. Adding food from another canteen opens this instead:
 * go to the cart and place that order first, or start a new cart with the new item.
 */
export function CartConflictDialog() {
  const conflict = useCartStore((s) => s.conflict);
  if (!conflict) return null;
  return <Dialog />;
}

function Dialog() {
  const conflict = useCartStore((s) => s.conflict)!;
  const dismiss = useCartStore((s) => s.dismissConflict);
  const replace = useCartStore((s) => s.replaceWithConflict);
  const toast = useNotifyStore((s) => s.push);
  const { data: vendors } = useApi(listVendors, [], 300_000);
  const name = (id: string | undefined, fallback?: string) =>
    vendors?.find((v) => v.id === id)?.name ?? fallback ?? "another canteen";
  const current = name(conflict.current.id, conflict.current.name);
  const next = name(conflict.line.vendorId, conflict.line.vendorName);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && dismiss();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [dismiss]);

  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center p-3 sm:items-center" role="dialog" aria-modal="true" aria-labelledby="cart-conflict-title">
      <button type="button" aria-label="Close" className="absolute inset-0 bg-[#07101f]/50" onClick={dismiss} />
      <div className="rise-in relative w-full max-w-md rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-raised)]">
        <span className="grid h-10 w-10 place-items-center rounded-full bg-brand-soft text-brand">
          <Store aria-hidden className="h-5 w-5" />
        </span>
        <h2 id="cart-conflict-title" className="mt-3 font-display text-lg font-bold">
          Your cart is from {current}
        </h2>
        <p className="mt-1 text-sm text-muted">
          A cart can hold one canteen at a time. Place your {current} order first, or start a new cart with{" "}
          {conflict.line.name} from {next}.
        </p>
        <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Link href="/customer/pre-orders" onClick={dismiss} className="inline-flex h-10 items-center justify-center rounded-full border border-border-strong bg-surface px-5 text-sm font-semibold hover:bg-surface-2">
            Go to my cart
          </Link>
          <Button
            onClick={() => {
              replace();
              toast("New cart started", `${conflict.line.quantity} × ${conflict.line.name} from ${next}`);
            }}
          >
            Start new cart
          </Button>
        </div>
      </div>
    </div>
  );
}
