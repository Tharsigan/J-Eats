"use client";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Panel";
import { Check, MapPin, Salad } from "lucide-react";
import { addAddress, deleteAddress, getPreferences, listAddresses, savePreferences, updateAddress } from "@/lib/api/customer";
import { listLocations, LOCATIONS_POLL_MS } from "@/lib/api/locations";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { useState } from "react";

/** Profile card: dietary preferences (checkout warns on a clash) and saved delivery addresses. */
export function PreferencesCard() {
  const { data: prefs, setData: setPrefs } = useApi(getPreferences, [], LOCATIONS_POLL_MS);
  const { data: addresses, reload: reloadAddresses } = useApi(listAddresses, [], LOCATIONS_POLL_MS);
  const { data: places } = useApi(() => listLocations("pickup"), [], LOCATIONS_POLL_MS);
  const [draft, setDraft] = useState<string[] | null>(null);
  const [label, setLabel] = useState("");
  const [locationId, setLocationId] = useState("");
  const [place, setPlace] = useState("");
  const [note, setNote] = useState("");
  const diet = useAction();
  const addr = useAction();

  const chosen = draft ?? prefs?.dietTags ?? [];
  const toggle = (id: string) => setDraft(chosen.includes(id) ? chosen.filter((t) => t !== id) : [...chosen, id]);

  async function saveDiet() {
    const next = await diet.run("save", () => savePreferences(chosen), "Dietary preferences saved.");
    if (next) {
      setPrefs(next);
      setDraft(null);
    }
  }

  async function saveAddress() {
    const pin = places?.find((p) => p.id === locationId);
    const done = await addr.run(
      "add",
      () => addAddress({ label, locationId: locationId || undefined, destination: place.trim() || pin?.name || "", note }),
      "Address saved.",
    );
    if (done) {
      setLabel("");
      setLocationId("");
      setPlace("");
      setNote("");
      reloadAddresses();
    }
  }

  async function act(key: string, fn: () => Promise<unknown>, message: string) {
    if (await addr.run(key, fn, message)) reloadAddresses();
  }

  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Panel
        title="Dietary preferences"
        description="Checkout warns you when a meal in your cart doesn't match these tags."
        icon={Salad}
      >
        <div className="flex flex-wrap gap-2">
          {(prefs?.options ?? []).map((t) => (
            <Button
              key={t.id}
              size="sm"
              variant={chosen.includes(t.id) ? "soft" : "outline"}
              title={t.description}
              onClick={() => toggle(t.id)}
              aria-pressed={chosen.includes(t.id)}
            >
              {chosen.includes(t.id) && <Check className="h-3.5 w-3.5" />}
              {t.label}
            </Button>
          ))}
        </div>
        {(prefs?.options ?? []).length === 0 && (
          <p className="text-sm text-muted">Dietary options load when J Eats is connected to its server.</p>
        )}
        <Button className="mt-4" size="sm" onClick={() => void saveDiet()} disabled={diet.busy === "save" || draft === null}>
          Save preferences
        </Button>
        {diet.message && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{diet.message}</p>}
        {diet.error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{diet.error}</p>}
      </Panel>
      <Panel
        title="Saved delivery addresses"
        description="Pick a saved place at checkout instead of typing it every time."
        icon={MapPin}
      >
        {(addresses ?? []).length === 0 ? (
          <p className="mb-4 text-sm text-muted">No saved addresses yet. Add one below.</p>
        ) : (
          <div className="mb-4 space-y-2">
            {(addresses ?? []).map((a) => (
              <div key={a.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border px-3 py-2.5">
                <div className="flex min-w-0 items-start gap-2.5">
                  <MapPin className="mt-0.5 h-4 w-4 shrink-0 text-muted" />
                  <div className="min-w-0">
                    <p className="text-sm font-semibold">
                      {a.label} {a.isDefault && <Badge tone="soft" className="ml-1">Default</Badge>}
                    </p>
                    <p className="text-xs text-muted">
                      {a.destination}
                      {a.note ? ` · ${a.note}` : ""}
                    </p>
                  </div>
                </div>
                <div className="flex gap-2">
                  {!a.isDefault && (
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={!!addr.busy}
                      onClick={() =>
                        void act(`def:${a.id}`, () => updateAddress(a.id, { isDefault: true }), `${a.label} is now your default.`)
                      }
                    >
                      Make default
                    </Button>
                  )}
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={!!addr.busy}
                    onClick={() => void act(`del:${a.id}`, () => deleteAddress(a.id), `${a.label} deleted.`)}
                  >
                    Delete
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
        <div className="border-t border-border pt-4">
          <p className="text-sm font-semibold">Add an address</p>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <label className="block text-sm font-semibold">
              Name
              <input className="field mt-1" value={label} maxLength={60} placeholder="Hostel, Lab…" onChange={(e) => setLabel(e.target.value)} />
            </label>
            <label className="block text-sm font-semibold">
              Campus location
              <select className="field mt-1" value={locationId} onChange={(e) => setLocationId(e.target.value)}>
                <option value="">Type a place instead</option>
                {(places ?? []).map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="block text-sm font-semibold">
              Place {locationId ? "· optional" : ""}
              <input
                className="field mt-1"
                value={place}
                maxLength={160}
                placeholder="Hostel Block C, room 214"
                onChange={(e) => setPlace(e.target.value)}
              />
            </label>
            <label className="block text-sm font-semibold">
              Note for the rider · optional
              <input className="field mt-1" value={note} maxLength={255} placeholder="Ring twice" onChange={(e) => setNote(e.target.value)} />
            </label>
          </div>
          <Button
            className="mt-3"
            size="sm"
            variant="soft"
            onClick={() => void saveAddress()}
            disabled={addr.busy === "add" || !label.trim() || !(locationId || place.trim())}
          >
            Save address
          </Button>
          {addr.message && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{addr.message}</p>}
          {addr.error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{addr.error}</p>}
        </div>
      </Panel>
    </div>
  );
}
