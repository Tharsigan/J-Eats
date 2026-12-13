"use client";

import { Panel } from "@/components/ui/Panel";
import { Bell } from "lucide-react";
import { getNotificationPreferences, saveNotificationPreferences } from "@/lib/api/notifications";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { cn } from "@/lib/utils";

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
