"use client";

import { Panel } from "@/components/ui/Panel";
import { Bell } from "lucide-react";
import { getNotificationPreferences, saveNotificationPreferences } from "@/lib/api/notifications";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { cn } from "@/lib/utils";
import { disablePush, enablePush, pushStatus, type PushStatus } from "@/lib/push";
import { useEffect, useState } from "react";

/** Which notifications this user gets in the app and by email. Each switch saves straight away. */
export function NotificationPreferencesCard({ className }: { className?: string }) {
  const { data, setData } = useApi(getNotificationPreferences, [], 300_000);
  const save = useAction();
  const rows = data ?? [];
  if (rows.length === 0) return null;

  async function change(category: string, key: "inApp" | "email", value: boolean) {
    const next = await save.run(`${category}:${key}`, () => saveNotificationPreferences([{ category, [key]: value }]));
    if (next) setData(next);
  }

  return (
    <Panel className={cn("mt-4", className)} title="Notifications" description="Choose what shows under the bell and what J Eats emails you." icon={Bell}>
      <div className="-my-2 divide-y divide-border">
        <PhoneAlertsRow />
        {rows.map((p) => (
          <div key={p.category} className="flex flex-wrap items-center justify-between gap-3 py-3">
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold">{p.label}</p>
              <p className="text-xs text-muted">{p.locked ? `${p.description} Always on.` : p.description}</p>
            </div>
            <div className="flex gap-2 text-xs font-semibold">
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1.5 has-[:checked]:border-brand/40 has-[:checked]:bg-brand-soft has-[:checked]:text-brand">
                <input
                  type="checkbox"
                  className="accent-brand"
                  checked={p.inApp}
                  disabled={p.locked || !!save.busy}
                  onChange={(e) => void change(p.category, "inApp", e.target.checked)}
                />
                In app
              </label>
              <label className={cn("inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-border bg-surface px-3 py-1.5 has-[:checked]:border-brand/40 has-[:checked]:bg-brand-soft has-[:checked]:text-brand", !p.emailAvailable && "cursor-not-allowed text-muted")}>
                <input
                  type="checkbox"
                  className="accent-brand"
                  checked={p.email}
                  disabled={p.locked || !p.emailAvailable || !!save.busy}
                  onChange={(e) => void change(p.category, "email", e.target.checked)}
                />
                Email
              </label>
            </div>
          </div>
        ))}
      </div>
      {save.error && <p className="note-danger mt-2 rounded-xl px-3 py-2 text-sm">{save.error}</p>}
    </Panel>
  );
}

const STATUS_TEXT: Record<PushStatus, string> = {
  on: "On for this device. Order updates and messages arrive here, even when J Eats is closed (if J Eats can send phone alerts).",
  off: "Off for this device. Turn on to get order updates and messages as phone notifications.",
  denied: "Blocked in this browser's settings. Allow notifications for J Eats there, then come back.",
  unsupported: "This browser can't show notifications.",
  "ios-needs-home-screen": "On iPhone: Share, then \u201cAdd to Home Screen\u201d, open J Eats from there and turn alerts on.",
};

/** Phone notifications for this browser: the in-app switches above also decide what gets pushed. */
function PhoneAlertsRow() {
  const [status, setStatus] = useState<PushStatus | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let alive = true;
    void pushStatus().then((s) => alive && setStatus(s));
    return () => {
      alive = false;
    };
  }, []);
  if (!status) return null;
  async function toggle() {
    setBusy(true);
    if (status === "on") {
      await disablePush({ remember: true });
      setStatus("off");
    } else setStatus(await enablePush());
    setBusy(false);
  }
  const canToggle = status === "on" || status === "off";
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 py-3">
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold">Phone alerts</p>
        <p className="text-xs text-muted">{STATUS_TEXT[status]}</p>
      </div>
      {canToggle && (
        <button
          type="button"
          disabled={busy}
          onClick={() => void toggle()}
          className={cn(
            "rounded-full border px-3 py-1.5 text-xs font-semibold",
            status === "on" ? "border-border bg-surface hover:bg-surface-2" : "border-brand bg-brand text-on-brand hover:bg-brand-hover",
          )}
        >
          {status === "on" ? "Turn off" : "Turn on"}
        </button>
      )}
    </div>
  );
}
