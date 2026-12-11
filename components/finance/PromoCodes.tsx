"use client";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import {
  createMyPromo,
  listMyPromos,
  listPromos,
  updateMyPromo,
  updatePromo,
  type Promo,
  type PromoKind,
} from "@/lib/api/finance";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { formatRs, formatWhen } from "@/lib/utils";
import { useState } from "react";

function Notes({ error, message }: { error?: string; message?: string }) {
  return (
    <>
      {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
      {message && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{message}</p>}
    </>
  );
}

// Cafeterias fund their own codes; free delivery isn't offered because the rider fee is the rider's cash.
const KINDS: { id: PromoKind; label: string }[] = [
  { id: "percent", label: "Percent off food" },
  { id: "fixed", label: "Rupees off food" },
];

function describe(p: Promo) {
  const off = p.kind === "percent" ? `${p.value}% off${p.maxDiscount ? ` (max ${formatRs(p.maxDiscount)})` : ""}` : p.kind === "fixed" ? `${formatRs(p.value)} off` : "Free delivery";
  const rules = [
    p.minSubtotal ? `min ${formatRs(p.minSubtotal)}` : "",
    p.firstOrderOnly ? "first order only" : "",
    p.perUserLimit ? `${p.perUserLimit} per customer` : "",
    p.maxUses ? `${p.maxUses} uses in total` : "",
    p.endsAt ? `ends ${formatWhen(p.endsAt)}` : "",
  ].filter(Boolean);
  return [off, ...rules].join(" · ");
}

const EMPTY_PROMO = { code: "", description: "", kind: "percent" as PromoKind, value: 10, maxDiscount: "", minSubtotal: 0, firstOrderOnly: false, maxUses: "", endsAt: "" };

/**
 * Promo codes (11 Dec 2026): J Eats offers none. A cafeteria creates codes for its own food and
 * pays for the discount (scope "cafeteria"). Admins can only see every code and switch one off.
 */
export function PromoCodes({ scope }: { scope: "admin" | "cafeteria" }) {
  const mine = scope === "cafeteria";
  const { data: promos, reload } = useApi(mine ? listMyPromos : listPromos);
  const [form, setForm] = useState(EMPTY_PROMO);
  const [open, setOpen] = useState(false);
  const { busy, error, message, run } = useAction();
  const set = <K extends keyof typeof EMPTY_PROMO>(k: K, v: (typeof EMPTY_PROMO)[K]) => setForm((f) => ({ ...f, [k]: v }));

  async function create() {
    const made = await run(
      "create",
      () =>
        createMyPromo({
          code: form.code.trim().toUpperCase(),
          description: form.description.trim(),
          kind: form.kind,
          value: Number(form.value),
          maxDiscount: form.kind === "percent" && form.maxDiscount ? Number(form.maxDiscount) : null,
          minSubtotal: Number(form.minSubtotal) || 0,
          firstOrderOnly: form.firstOrderOnly,
          maxUses: form.maxUses ? Number(form.maxUses) : null,
          endsAt: form.endsAt ? new Date(`${form.endsAt}T23:59:00`).toISOString() : null,
        }),
      (p) => `${p.code} created. Customers can use it on your food at checkout now; your cafeteria pays the discount.`,
    );
    if (made) {
      void reload();
      setForm(EMPTY_PROMO);
      setOpen(false);
    }
  }

  return (
    <Card id="promos">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-bold">{mine ? "Your promo codes" : "Promo codes"}</h2>
        {mine && (
          <Button size="sm" onClick={() => setOpen((v) => !v)}>
            {open ? "Close form" : "+ New promo code"}
          </Button>
        )}
      </div>
      <p className="mt-1 text-sm text-muted">
        {mine
          ? "Codes work only on your cafeteria's food, and the discount comes out of your earnings. J Eats adds nothing and takes nothing."
          : "J Eats offers no promo codes. Each cafeteria creates and pays for its own; you can switch a code off here. Old J Eats codes no longer work at checkout."}
      </p>
      {mine && open && (
        <form
          className="mt-3 grid gap-3 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            void create();
          }}
        >
          <label className="text-sm font-semibold">
            Code
            <input className="field mt-1 uppercase" required maxLength={20} value={form.code} onChange={(e) => set("code", e.target.value.replace(/[^a-zA-Z0-9]/g, ""))} />
          </label>
          <label className="text-sm font-semibold">
            Kind
            <select className="field mt-1" value={form.kind} onChange={(e) => set("kind", e.target.value as PromoKind)}>
              {KINDS.map((k) => (
                <option key={k.id} value={k.id}>
                  {k.label}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm font-semibold sm:col-span-2">
            Description customers see
            <input className="field mt-1" required maxLength={160} value={form.description} onChange={(e) => set("description", e.target.value)} />
          </label>
          <label className="text-sm font-semibold">
            {form.kind === "percent" ? "Percent off" : "Rupees off"}
            <input className="field mt-1" type="number" min={1} max={form.kind === "percent" ? 100 : undefined} value={form.value} onChange={(e) => set("value", Number(e.target.value))} />
          </label>
          {form.kind === "percent" && (
            <label className="text-sm font-semibold">
              Max discount (Rs., optional)
              <input className="field mt-1" type="number" min={1} value={form.maxDiscount} onChange={(e) => set("maxDiscount", e.target.value)} />
            </label>
          )}
          <label className="text-sm font-semibold">
            Minimum meal subtotal (Rs.)
            <input className="field mt-1" type="number" min={0} value={form.minSubtotal} onChange={(e) => set("minSubtotal", Number(e.target.value))} />
          </label>
          <label className="text-sm font-semibold">
            Total uses allowed (optional)
            <input className="field mt-1" type="number" min={1} value={form.maxUses} onChange={(e) => set("maxUses", e.target.value)} />
          </label>
          <label className="text-sm font-semibold">
            Last day (optional)
            <input className="field mt-1" type="date" value={form.endsAt} onChange={(e) => set("endsAt", e.target.value)} />
          </label>
          <label className="flex items-center gap-2 text-sm font-semibold">
            <input type="checkbox" checked={form.firstOrderOnly} onChange={(e) => set("firstOrderOnly", e.target.checked)} />
            First order only
          </label>
          <div className="sm:col-span-2">
            <Button type="submit" disabled={busy === "create"}>
              {busy === "create" ? "Saving…" : "Create promo code"}
            </Button>
          </div>
        </form>
      )}
      <Notes error={error} message={message} />
      <div className="mt-3">
        {promos?.length === 0 && <p className="text-sm text-muted">No promo codes yet.</p>}
        {(promos ?? []).map((p) => (
          <div key={p.code} className="flex flex-wrap items-center justify-between gap-2 border-t border-border py-3 first:border-t-0">
            <div>
              <p className="font-semibold">
                {p.code} {p.active ? <Badge tone="soft">Active</Badge> : <Badge tone="muted">Off</Badge>}
              </p>
              <p className="text-sm">{p.description}</p>
              <p className="text-xs text-muted">
                {!mine && (p.vendorName ?? p.vendorId ? `${p.vendorName ?? p.vendorId} · ` : "J Eats code (no longer accepted) · ")}
                {describe(p)} · used {p.uses} time{p.uses === 1 ? "" : "s"}
              </p>
            </div>
            <Button
              size="sm"
              variant={p.active ? "outline" : "soft"}
              disabled={!!busy}
              onClick={() =>
                void run(
                  p.code,
                  () => (mine ? updateMyPromo : updatePromo)(p.code, { active: !p.active }),
                  `${p.code} ${p.active ? "turned off" : "turned on"}.`,
                ).then((r) => r && reload())
              }
            >
              {p.active ? "Turn off" : "Turn on"}
            </Button>
          </div>
        ))}
      </div>
    </Card>
  );
}
