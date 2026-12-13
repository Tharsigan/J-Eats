"use client";

import { useState } from "react";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { DISPATCH_LIMITS, getDispatch, saveDispatchSettings, type DispatchSettings } from "@/lib/api/admin";
import { isLive } from "@/lib/api/client";
import { useAction, useApi } from "@/lib/hooks/useApi";

const FIELDS: { key: keyof typeof DISPATCH_LIMITS; label: string; hint: string }[] = [
  { key: "offerSeconds", label: "Seconds a rider has to accept", hint: "Then the job goes to the next nearest rider." },
  { key: "maxOffers", label: "Riders asked in turn", hint: "After this many, the job goes to the open board for every rider." },
  { key: "radiusM", label: "Furthest rider from the canteen (metres)", hint: "Riders farther away aren't offered the job." },
  { key: "presenceFreshSeconds", label: "Location counts for (seconds)", hint: "A rider whose last location is older isn't offered jobs." },
];

/**
 * System Settings: automatic rider assignment (backend/dispatch.py). Turn it on or off, set the
 * offer rules, and see which jobs are being offered right now and which wait on the open board.
 */
export function DispatchSettingsCard() {
  const { data, reload } = useApi(getDispatch, [], 15_000);
  const [draft, setDraft] = useState<DispatchSettings | null>(null);
  const { busy, error, message, run } = useAction();
  const form = draft ?? data?.settings ?? null;
  const dirty = !!draft && JSON.stringify(draft) !== JSON.stringify(data?.settings);
  const set = <K extends keyof DispatchSettings>(k: K, v: DispatchSettings[K]) => form && setDraft({ ...form, [k]: v });
  const open = (data?.jobs ?? []).filter((j) => j.status === "open");
  const offered = open.filter((j) => j.offeredTo);
  const board = open.length - offered.length;

  return (
    <Card>
      <h2 className="font-bold">Automatic rider assignment</h2>
      <p className="mt-1 text-sm text-muted">
        When a delivery job opens, J Eats offers it to the nearest online rider with a fresh location, one rider
        at a time. If nobody accepts, it goes to the open board. You can also assign a rider by hand from Live orders.
        {!isLive("admin") && " In the browser demo, riders' positions are simulated."}
      </p>
      {form ? (
        <form
          className="mt-3 grid gap-3 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault();
            void run("dispatch", () => saveDispatchSettings(form), "Rider assignment settings saved.").then((r) => {
              if (r) {
                setDraft(null);
                void reload();
              }
            });
          }}
        >
          <label className="flex items-center gap-2 text-sm font-semibold sm:col-span-2">
            <input type="checkbox" checked={form.autoDispatch} onChange={(e) => set("autoDispatch", e.target.checked)} />
            Offer new deliveries to the nearest rider automatically
          </label>
          {FIELDS.map((f) => (
            <label key={f.key} className="text-sm font-semibold">
              {f.label}
              <input
                className="field mt-1"
                type="number"
                min={DISPATCH_LIMITS[f.key][0]}
                max={DISPATCH_LIMITS[f.key][1]}
                value={form[f.key]}
                disabled={!form.autoDispatch}
                onChange={(e) => set(f.key, Number(e.target.value))}
              />
              <span className="mt-1 block text-xs font-normal text-muted">{f.hint}</span>
            </label>
          ))}
          <div className="flex gap-2 sm:col-span-2">
            <Button type="submit" variant="soft" size="sm" disabled={!dirty || busy === "dispatch"}>
              Save assignment settings
            </Button>
            {dirty && (
              <Button type="button" size="sm" variant="ghost" onClick={() => setDraft(null)}>
                Discard changes
              </Button>
            )}
          </div>
        </form>
      ) : (
        <p className="mt-2 text-sm text-muted">{error ? "" : "Loading…"}</p>
      )}
      {data && (
        <div className="mt-4 text-sm">
          <p className="font-semibold">
            Right now: {offered.length} {offered.length === 1 ? "job" : "jobs"} being offered · {board} on the open board
          </p>
          {offered.length > 0 && (
            <ul className="mt-1 space-y-0.5 text-muted">
              {offered.map((j) => (
                <li key={j.id}>
                  {j.orderId ?? j.id}: offered to {j.offeredToName ?? "a rider"}
                  {j.offerCount ? ` (try ${j.offerCount})` : ""}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
      {message && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{message}</p>}
    </Card>
  );
}
