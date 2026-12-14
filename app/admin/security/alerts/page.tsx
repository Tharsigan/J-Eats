"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/Panel";
import { acknowledgeSecurityAlert, listSecurityAlerts, type SecurityAlert } from "@/lib/api/adminSecurity";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { formatWhen } from "@/lib/utils";
import { TriangleAlert } from "lucide-react";
import { useState } from "react";

export default function SecurityAlertsPage() {
  const [status, setStatus] = useState("open");
  const { data, loading, error: loadError, reload } = useApi(() => listSecurityAlerts({ status, limit: 50 }), [status]);
  const { busy, error, message, run } = useAction();

  async function ack(a: SecurityAlert) {
    const ok = await run(`ack-${a.id}`, () => acknowledgeSecurityAlert(a.id), "Alert acknowledged.");
    if (ok) void reload();
  }

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Admin / Security Centre / Alerts"
        title="Security alerts."
        subtitle="Threshold-based signals from audit events. Wording stays cautious — these indicate suspicious activity, not confirmed compromise."
      />

      <div className="flex flex-wrap gap-2">
        {(["open", "acknowledged", "all"] as const).map((s) => (
          <Button key={s} size="sm" variant={status === s ? "soft" : "outline"} onClick={() => setStatus(s)}>
            {s === "all" ? "All" : s[0].toUpperCase() + s.slice(1)}
          </Button>
        ))}
      </div>

      {(error || loadError) && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error || loadError}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      {loading && !data && (
        <Card>
          <p className="text-sm text-muted">Loading alerts…</p>
        </Card>
      )}
      {data?.length === 0 && (
        <div className="panel">
          <EmptyState icon={TriangleAlert} title="No alerts here">
            When repeated failures or rate limits cross soft thresholds, they appear here.
          </EmptyState>
        </div>
      )}

      <ul className="space-y-3">
        {(data ?? []).map((a) => (
          <li key={a.id}>
            <Card className="space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={a.severity === "critical" ? "danger" : a.severity === "warning" ? "warn" : "muted"}>{a.severity}</Badge>
                <Badge tone="muted">{a.status}</Badge>
                <Badge tone="muted">{a.category}</Badge>
                <span className="text-xs text-muted">×{a.count} · last {formatWhen(a.lastSeenAt)}</span>
              </div>
              <h2 className="font-bold">{a.title}</h2>
              <p className="text-sm text-muted">{a.body}</p>
              <p className="text-xs text-muted">
                Actor {a.actorId ?? "—"}
                {a.targetId ? ` · ${a.targetType ?? "target"} ${a.targetId}` : ""}
                {a.auditEventId ? ` · audit ${a.auditEventId}` : ""}
              </p>
              {a.status === "open" && (
                <Button size="sm" disabled={!!busy} onClick={() => void ack(a)}>
                  Acknowledge
                </Button>
              )}
            </Card>
          </li>
        ))}
      </ul>
    </div>
  );
}
