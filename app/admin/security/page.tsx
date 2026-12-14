"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Card } from "@/components/ui/Card";
import { getSecuritySummary, type SecurityAlert, type SecurityAuditEvent } from "@/lib/api/adminSecurity";
import { useApi } from "@/lib/hooks/useApi";
import { formatWhen } from "@/lib/utils";
import { Shield } from "lucide-react";
import Link from "next/link";

function Stat({ label, value, hint }: { label: string; value: number | string; hint?: string }) {
  return (
    <div className="rounded-xl border border-border bg-surface px-4 py-3">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">{label}</p>
      <p className="mt-1 font-display text-2xl font-bold text-navy dark:text-text">{value}</p>
      {hint ? <p className="mt-1 text-xs text-muted">{hint}</p> : null}
    </div>
  );
}

function severityTone(s: SecurityAlert["severity"]) {
  if (s === "critical") return "danger" as const;
  if (s === "warning") return "warn" as const;
  return "muted" as const;
}

export default function AdminSecurityPage() {
  const { data, loading, error } = useApi(getSecuritySummary);

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Admin / Security Centre"
        title="Campus Shield."
        subtitle="Live security overview from structured audit events — failed sign-ins, MFA, rate limits, sessions and alerts. No secrets are shown here."
      />

      <div className="flex flex-wrap gap-2 text-sm">
        <Link className="rounded-lg border border-border px-3 py-1.5 font-semibold hover:bg-surface" href="/admin/security/audit">
          Audit explorer
        </Link>
        <Link className="rounded-lg border border-border px-3 py-1.5 font-semibold hover:bg-surface" href="/admin/security/alerts">
          Alerts
        </Link>
        <Link className="rounded-lg border border-border px-3 py-1.5 font-semibold hover:bg-surface" href="/admin/security/sessions">
          Sessions & MFA
        </Link>
      </div>

      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
      {loading && !data && (
        <Card>
          <p className="text-sm text-muted">Loading security overview…</p>
        </Card>
      )}

      {data && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Events (24h)" value={data.totalEvents} hint="Structured audit rows" />
            <Stat label="Failed logins" value={data.failedLogins} />
            <Stat label="MFA failures" value={data.mfaFailures} />
            <Stat label="Rate limited" value={data.rateLimited} />
            <Stat label="Open alerts" value={data.openAlerts} hint={data.criticalAlerts ? `${data.criticalAlerts} critical` : undefined} />
            <Stat label="Active sessions" value={data.activeSessions} />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card className="space-y-3">
              <h2 className="flex items-center gap-2 font-bold">
                <Shield className="h-4 w-4 text-[var(--role)]" aria-hidden />
                Recent alerts
              </h2>
              {data.recentAlerts.length === 0 ? (
                <p className="text-sm text-muted">No security alerts yet.</p>
              ) : (
                <ul className="space-y-2">
                  {data.recentAlerts.map((a) => (
                    <li key={a.id} className="rounded-lg border border-border px-3 py-2 text-sm">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={severityTone(a.severity)}>{a.severity}</Badge>
                        <Badge tone="muted">{a.status}</Badge>
                        <span className="text-xs text-muted">{formatWhen(a.lastSeenAt)}</span>
                      </div>
                      <p className="mt-1 font-semibold">{a.title}</p>
                      <p className="text-muted">{a.body}</p>
                    </li>
                  ))}
                </ul>
              )}
              <Link href="/admin/security/alerts" className="text-sm font-semibold text-[var(--role)]">
                View all alerts →
              </Link>
            </Card>

            <Card className="space-y-3">
              <h2 className="font-bold">Recent admin security actions</h2>
              {data.recentAdminActions.length === 0 ? (
                <p className="text-sm text-muted">No administrative security actions in the last 24 hours.</p>
              ) : (
                <ul className="space-y-2">
                  {data.recentAdminActions.map((e: SecurityAuditEvent) => (
                    <li key={e.id} className="rounded-lg border border-border px-3 py-2 text-sm">
                      <div className="flex flex-wrap gap-2 text-xs text-muted">
                        <span>{formatWhen(e.occurredAt)}</span>
                        <span>{e.action}</span>
                        <span>{e.outcome}</span>
                      </div>
                      <p className="mt-0.5">
                        Actor {e.actorId ?? "—"}
                        {e.targetId ? ` · target ${e.targetId}` : ""}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
              <Link href="/admin/security/audit" className="text-sm font-semibold text-[var(--role)]">
                Open audit explorer →
              </Link>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
