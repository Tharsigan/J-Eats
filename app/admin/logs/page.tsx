"use client";

import { DispatchSettingsCard } from "@/components/admin/DispatchSettingsCard";
import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { getLogs, getPricingChanges, getSettings, resetDemoData, saveSettings } from "@/lib/api/admin";
import { isLive } from "@/lib/api/client";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { useAuthStore } from "@/lib/stores/auth";
import { useCartStore } from "@/lib/stores/cart";
import type { FeeRate, PlatformSettings, PricingChange } from "@/lib/types";
import { MAX_RIDER_FEE, RIDER_FEE_CATEGORY } from "@/lib/riderFee";
import { formatRs, formatWhen } from "@/lib/utils";
import { useRouter } from "next/navigation";
import { useState } from "react";

const LEVELS = ["all", "info", "ok", "warn", "error"] as const;
const resetOff = isLive("admin");

/** Timings stored by the Flask API (5 to 240 minutes each). Hidden in the browser demo, which has none. */
const TIMINGS: { key: "deliveryTargetMinutes" | "acceptTimeoutMinutes" | "jobAbandonMinutes" | "preorderReminderMinutes"; label: string; hint: string }[] = [
  { key: "deliveryTargetMinutes", label: "On-time delivery target (minutes)", hint: "A delivery counts as on time when the rider finishes within this many minutes of accepting." },
  { key: "acceptTimeoutMinutes", label: "Auto-cancel unaccepted orders after (minutes)", hint: "Orders a cafeteria has not accepted by then are cancelled and refunded." },
  { key: "jobAbandonMinutes", label: "Reopen uncollected rider jobs after (minutes)", hint: "A job a rider accepted but has not picked up goes back to other riders." },
  { key: "preorderReminderMinutes", label: "Pre-order reminder (minutes before)", hint: "When the cafeteria and customer are reminded about a pre-order." },
];

export default function LogsPage() {
  const router = useRouter();
  const { data: logs } = useApi(getLogs);
  const { data: saved, reload: reloadSaved } = useApi(getSettings);
  const { data: history, reload: reloadHistory } = useApi(getPricingChanges);
  const [draft, setForm] = useState<PlatformSettings | null>(null);
  const [level, setLevel] = useState<(typeof LEVELS)[number]>("all");
  const [confirmReset, setConfirmReset] = useState(false);
  const logout = useAuthStore((s) => s.logout);
  const clearCart = useCartStore((s) => s.clear);
  const { busy, error, message, run } = useAction();

  const form = draft ?? saved ?? null;

  const rows = (logs ?? []).filter((l) => level === "all" || l.level === level);
  const set = <K extends keyof PlatformSettings>(k: K, v: PlatformSettings[K]) => setForm(form ? { ...form, [k]: v } : null);
  const dirty = form && saved && JSON.stringify(form) !== JSON.stringify(saved);

  async function reset() {
    const ok = await run("reset", resetDemoData, "Demo data restored.");
    if (ok) {
      clearCart();
      logout();
      router.push("/login");
    }
  }

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Admin / System Settings & Role Access"
        title="Who can do what, and what just happened."
        subtitle="Platform settings, role access and the live activity log."
      />
      <Card>
        <h2 className="font-bold">Platform settings</h2>
        {form ? (
          <form
            className="mt-3 grid gap-3 sm:grid-cols-2"
            onSubmit={(e) => {
              e.preventDefault();
              void run("save", () => saveSettings(form), "Settings saved. New orders use the new values; orders already placed keep theirs.").then((r) => {
                if (r) {
                  setForm(null);
                  void reloadSaved();
                  void reloadHistory();
                }
              });
            }}
          >
            <div className="text-sm sm:col-span-2">
              <p className="font-semibold">Weather (rider fee)</p>
              <div className="mt-1 flex flex-wrap gap-2">
                {(["normal", "rainy"] as const).map((w) => (
                  <Button key={w} type="button" size="sm" variant={(form.weatherMode ?? "normal") === w ? "primary" : "outline"} onClick={() => set("weatherMode", w)}>
                    {w === "normal" ? "Normal season" : "Rainy season"}
                  </Button>
                ))}
              </div>
              <p className="mt-1 text-xs text-muted">
                Customers pay the rider in cash; J Eats takes nothing. New orders use the rates in force when they are placed;
                orders already placed never change. Every change is recorded with your name.
              </p>
              <RateGrid rates={form.riderFees ?? []} onChange={(r) => set("riderFees", r)} />
            </div>
            <label className="text-sm font-semibold">
              Delivery fee, older orders only (Rs.)
              <input className="field mt-1" type="number" min={0} value={form.deliveryFee} onChange={(e) => set("deliveryFee", Number(e.target.value))} />
            </label>
            <label className="text-sm font-semibold">
              Rider payout, older orders only (Rs.)
              <input className="field mt-1" type="number" min={0} value={form.riderPayout} onChange={(e) => set("riderPayout", Number(e.target.value))} />
            </label>
            <label className="text-sm font-semibold">
              Cash orders accepted until (hour, 0–23)
              <input
                className="field mt-1"
                type="number"
                min={0}
                max={23}
                value={form.cashCutoffHour}
                onChange={(e) => set("cashCutoffHour", Number(e.target.value))}
              />
            </label>
            <label className="text-sm font-semibold">
              Max active jobs per rider
              <input
                className="field mt-1"
                type="number"
                min={1}
                max={3}
                value={form.maxActiveJobsPerRider}
                onChange={(e) => set("maxActiveJobsPerRider", Number(e.target.value))}
              />
            </label>
            {TIMINGS.filter((t) => form[t.key] !== undefined).map((t) => (
              <label key={t.key} className="text-sm font-semibold">
                {t.label}
                <input
                  className="field mt-1"
                  type="number"
                  min={5}
                  max={240}
                  value={form[t.key] ?? ""}
                  onChange={(e) => set(t.key, Number(e.target.value))}
                />
                <span className="mt-1 block text-xs font-normal text-muted">{t.hint}</span>
              </label>
            ))}
            <label className="flex items-center gap-2 text-sm font-semibold sm:col-span-2">
              <input type="checkbox" checked={form.orderingOpen} onChange={(e) => set("orderingOpen", e.target.checked)} />
              Ordering open for customers
            </label>
            <div className="flex gap-2 sm:col-span-2">
              <Button type="submit" variant="soft" size="sm" disabled={!dirty || busy === "save"}>
                Save settings
              </Button>
              {dirty && (
                <Button type="button" size="sm" variant="ghost" onClick={() => setForm(null)}>
                  Discard changes
                </Button>
              )}
            </div>
          </form>
        ) : (
          <p className="mt-2 text-sm text-muted">Loading settings…</p>
        )}
        {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
        {message && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{message}</p>}
      </Card>
      <DispatchSettingsCard />
      <PricingHistory rows={history ?? []} />
      <Card>
        <h2 className="font-bold">Role access</h2>
        <p className="mt-2 text-sm text-muted">
          Administrators approve customers, riders and cafeterias. Customers share the same ordering permissions regardless of identity label.
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <Badge tone="soft">Customer · order</Badge>
          <Badge tone="soft">Rider · delivery</Badge>
          <Badge tone="soft">Cafeteria · kitchen</Badge>
          <Badge tone="warn">Admin · restricted</Badge>
        </div>
      </Card>
      <Card>
        <h2 className="font-bold">Demo data</h2>
        <p className="mt-2 text-sm text-muted">
          {resetOff
            ? "The admin tools are using the MariaDB database, so the browser demo reset is turned off. Your database is never reset from here."
            : "All demo data lives in this browser's localStorage. Resetting restores the original seed (orders, users, wallets) and signs you out."}
        </p>
        <div className="mt-3 flex gap-2">
          {confirmReset ? (
            <>
              <Button variant="danger" size="sm" disabled={busy === "reset"} onClick={() => void reset()}>
                Yes, reset everything
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setConfirmReset(false)}>
                Cancel
              </Button>
            </>
          ) : (
            <Button variant="outline" size="sm" disabled={resetOff} onClick={() => setConfirmReset(true)}>
              Reset demo data
            </Button>
          )}
        </div>
      </Card>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-2 font-bold">Activity log</h2>
        {LEVELS.map((l) => (
          <Button key={l} size="sm" variant={level === l ? "soft" : "outline"} onClick={() => setLevel(l)} className="uppercase">
            {l}
          </Button>
        ))}
      </div>
      {rows.length === 0 && <Card className="text-sm text-muted">No log entries.</Card>}
      {rows.slice(0, 100).map((l) => (
        <Card key={l.id} className="flex items-start justify-between gap-3 py-3">
          <div>
            <p className={`text-xs uppercase tracking-wide ${l.level === "warn" ? "text-warn" : l.level === "ok" ? "text-brand" : "text-muted"}`}>
              {l.level}
            </p>
            <p>{l.msg}</p>
          </div>
          <span className="shrink-0 text-xs text-muted">{formatWhen(l.createdAt, l.at)}</span>
        </Card>
      ))}
    </div>
  );
}

/** Normal and rainy delivery fee per customer category (whole rupees, normal ≤ rainy ≤ the maximum). */
function RateGrid({ rates, onChange }: { rates: FeeRate[]; onChange: (r: FeeRate[]) => void }) {
  const edit = (i: number, key: "normal" | "rainy", value: string) =>
    onChange(rates.map((r, j) => (j === i ? { ...r, [key]: value === "" ? Number.NaN : Number(value) } : r)));
  if (rates.length === 0) return null;
  return (
    <div className="-mx-1 overflow-x-auto px-1">
    <table className="mt-2 w-full max-w-lg text-sm">
      <thead>
        <tr className="text-left text-xs text-muted">
          <th className="py-1 font-semibold">Customer</th>
          <th className="py-1 font-semibold">Normal (Rs.)</th>
          <th className="py-1 font-semibold">Rainy (Rs.)</th>
          <th className="py-1 font-semibold">Rain part</th>
        </tr>
      </thead>
      <tbody>
        {rates.map((r, i) => (
          <tr key={r.category}>
            <td className="py-1 pr-2">{RIDER_FEE_CATEGORY[r.category] ?? r.category}</td>
            {(["normal", "rainy"] as const).map((k) => (
              <td key={k} className="py-1 pr-2">
                <input
                  className="field h-9 w-24"
                  type="number"
                  min={0}
                  max={MAX_RIDER_FEE}
                  step={1}
                  value={Number.isNaN(r[k]) ? "" : r[k]}
                  onChange={(e) => edit(i, k, e.target.value)}
                  aria-label={`${RIDER_FEE_CATEGORY[r.category] ?? r.category} ${k} fee`}
                />
              </td>
            ))}
            <td className="py-1 text-muted">{Number.isFinite(r.rainy - r.normal) ? `+${formatRs(r.rainy - r.normal)}` : "–"}</td>
          </tr>
        ))}
      </tbody>
    </table>
    </div>
  );
}

function changeText(c: PricingChange): string {
  if (c.field === "weather_mode") return `Rain switch: ${c.oldValue ?? "–"} → ${c.newValue}`;
  const who = c.category ? (RIDER_FEE_CATEGORY[c.category] ?? c.category) : "";
  const from = c.oldValue != null ? formatRs(Number(c.oldValue)) : "–";
  return `${who} ${c.column} fee: ${from} → ${formatRs(Number(c.newValue))}`;
}

/** Who changed delivery pricing, when, and from what to what (newest first). */
function PricingHistory({ rows }: { rows: PricingChange[] }) {
  return (
    <Card>
      <h2 className="font-bold">Delivery fee history</h2>
      {rows.length === 0 ? (
        <p className="mt-2 text-sm text-muted">No changes yet: the starting rates apply.</p>
      ) : (
        <ul className="mt-2 divide-y divide-line text-sm">
          {rows.slice(0, 30).map((c) => (
            <li key={c.id} className="flex flex-wrap justify-between gap-2 py-2">
              <span>{changeText(c)}</span>
              <span className="text-muted">
                {c.note ? `${c.note} · ` : ""}
                {c.adminName ?? (c.changedBy ? c.changedBy : "System")} · {formatWhen(c.changedAt)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
