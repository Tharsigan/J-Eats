"use client";

import { Card } from "@/components/ui/Card";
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
    <Card className={cn("mt-4", className)}>
      <p className="text-sm font-semibold">Notifications</p>
      <p className="text-xs text-muted">Choose what shows under the bell and what J Eats emails you.</p>
      <div className="mt-3 divide-y divide-border">
        {rows.map((p) => (
          <div key={p.category} className="flex flex-wrap items-center justify-between gap-3 py-2">
            <div className="min-w-0 flex-1">
              <p className="text-sm font-semibold">{p.label}</p>
              <p className="text-xs text-muted">{p.locked ? `${p.description} Always on.` : p.description}</p>
            </div>
            <div className="flex gap-4 text-xs font-semibold">
              <label className="inline-flex items-center gap-1.5">
                <input
                  type="checkbox"
                  className="accent-brand"
                  checked={p.inApp}
                  disabled={p.locked || !!save.busy}
                  onChange={(e) => void change(p.category, "inApp", e.target.checked)}
                />
                In app
              </label>
              <label className={cn("inline-flex items-center gap-1.5", !p.emailAvailable && "text-muted")}>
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
    </Card>
  );
}
