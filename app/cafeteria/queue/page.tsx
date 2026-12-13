"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Panel";
import { BarChart3, Users } from "lucide-react";
import { broadcastQueue, getMyVendor, getQueue, getVendorStats } from "@/lib/api/cafeteria";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { formatRs } from "@/lib/utils";
import { useState } from "react";

export default function QueuePage() {
  const { data: queue } = useApi(getQueue);
  const { data: vendor } = useApi(getMyVendor);
  const { data: stats } = useApi(() => getVendorStats("week"), []);
  const [n, setN] = useState<number | null>(null);
  const { busy, message, error, run } = useAction();

  const value = n ?? queue?.queueLength ?? 0;
  const hours = stats?.byHour ?? [];
  const max = Math.max(1, ...hours.map((p) => p.value));
  const waitMin = Math.round(value * 1.5);
  const peak = hours.reduce<{ hour: string; value: number } | null>((best, p) => (p.value > (best?.value ?? 0) ? p : best), null);

  return (
    <div className="space-y-6">
      <PageIntro
        crumb="Cafeteria / Analytics"
        title="See the lunch wave coming."
        subtitle="Broadcast your queue length to customers, plus this week's peak-hour chart."
      />
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Live queue" description={`People waiting at ${vendor?.name ?? "your counter"}`} icon={Users}>
          <div className="space-y-4">
          <p className="num font-display text-7xl font-extrabold tracking-[-0.04em] text-navy dark:text-text">{value}</p>
          <p className="text-sm text-muted">≈ {waitMin} min wait · currently broadcast: {queue?.queueLength ?? 0}</p>
          <input type="range" min={0} max={40} value={value} onChange={(e) => setN(Number(e.target.value))} className="w-full accent-brand" aria-label="People waiting" />
          <div className="flex flex-wrap gap-2">
            <Button
              disabled={busy === "b" || value === queue?.queueLength}
              onClick={() => void run("b", () => broadcastQueue(value), (r) => `Broadcast sent · ${r.queueLength} in line. Customers see it on Explore Food.`)}
            >
              Broadcast to campus
            </Button>
            <Button
              variant="outline"
              disabled={busy === "c" || (queue?.queueLength ?? 0) === 0}
              onClick={() =>
                void run("c", () => broadcastQueue(0), "Queue cleared · customers now see no wait at your counter.").then((r) => r && setN(null))
              }
            >
              Queue cleared
            </Button>
          </div>
          {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
          {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
          </div>
        </Panel>
        <Panel title="Orders by hour" description="Last 7 days" icon={BarChart3}>
          <div className="flex h-40 items-end gap-2">
            {hours.map((p) => (
              <div key={p.hour} className="flex h-full flex-1 flex-col items-center justify-end gap-1" title={`${p.value} orders`}>
                <div className="w-full max-w-10 rounded-t-md bg-[linear-gradient(180deg,var(--brand),color-mix(in_srgb,var(--brand)_70%,var(--navy)))]" style={{ height: `${Math.max(2, (p.value / max) * 100)}%` }} />
                <span className="text-[10px] text-muted">{p.hour}</span>
              </div>
            ))}
          </div>
          <p className="mt-4 text-sm text-muted">
            Week revenue {formatRs(stats?.sales ?? 0)} · {stats?.completed ?? 0} completed · busiest hour{" "}
            {peak ? `${peak.hour}:00` : "— (no orders yet)"}
          </p>
        </Panel>
      </div>
    </div>
  );
}
