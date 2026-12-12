"use client";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { updateProfile } from "@/lib/api/auth";
import { useAction } from "@/lib/hooks/useApi";
import { useAuthStore } from "@/lib/stores/auth";
import { useState } from "react";

/**
 * The rider's mobile number. J Eats needs it before a rider can accept deliveries
 * (customers who opted in and J Eats support call riders). Stored as +94...
 */
export function RiderPhoneCard({ highlight = false }: { highlight?: boolean }) {
  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const setSession = useAuthStore((s) => s.setSession);
  const { busy, error, message, run } = useAction();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(user?.phone ?? "");
  if (!user || user.role !== "courier") return null;
  const missing = !user.phone;
  if (!missing && !editing && !highlight) {
    return (
      <p className="text-xs text-muted">
        Mobile for deliveries: <span className="font-semibold">{user.phone}</span>{" "}
        <button type="button" className="underline" onClick={() => setEditing(true)}>
          Change
        </button>
      </p>
    );
  }
  return (
    <Card className={missing || highlight ? "note-warn" : ""}>
      <p className="text-sm font-semibold">{missing ? "Add your mobile number to accept deliveries" : "Your mobile number"}</p>
      <p className="mt-1 text-xs">The customer (only when you accept their order) and J Eats support use it to reach you. Sri Lankan mobiles only.</p>
      <form
        className="mt-2 flex flex-wrap gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void run("phone", () => updateProfile({ phone: value }), "Saved.").then((u) => {
            if (u && token) {
              setSession(u, token);
              setEditing(false);
            }
          });
        }}
      >
        <input className="field w-48" inputMode="tel" placeholder="077 123 4567" value={value} onChange={(e) => setValue(e.target.value)} aria-label="Mobile number" />
        <Button size="sm" type="submit" disabled={busy === "phone" || !value.trim()}>
          {busy === "phone" ? "Saving…" : "Save number"}
        </Button>
      </form>
      {error && <p className="mt-2 text-xs text-danger">{error}</p>}
      {message && <p className="mt-2 text-xs">{message}</p>}
    </Card>
  );
}
