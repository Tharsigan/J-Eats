"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { listSecurityAudit, type SecurityAuditEvent } from "@/lib/api/adminSecurity";
import { useAction } from "@/lib/hooks/useApi";
import { formatWhen } from "@/lib/utils";
import { useState } from "react";

const OUTCOMES = ["", "success", "failure", "denied", "rate_limited"] as const;

export default function SecurityAuditPage() {
  const [action, setAction] = useState("");
  const [actorId, setActorId] = useState("");
  const [targetType, setTargetType] = useState("");
  const [targetId, setTargetId] = useState("");
  const [outcome, setOutcome] = useState("");
  const [rows, setRows] = useState<SecurityAuditEvent[] | null>(null);
  const [selected, setSelected] = useState<SecurityAuditEvent | null>(null);
  const { busy, error, run } = useAction();

  async function search() {
    await run("search", async () => {
      const data = await listSecurityAudit({
        action: action || undefined,
        actorId: actorId || undefined,
        targetType: targetType || undefined,
        targetId: targetId || undefined,
        outcome: outcome || undefined,
        limit: 50,
      });
      setRows(data);
      setSelected(null);
      return true;
    });
  }

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Admin / Security Centre / Audit"
        title="Security audit explorer."
        subtitle="Read-only structured events. Filter by action, actor, target and outcome. Secrets, emails and codes are never stored in these rows."
      />

      <Card className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <label className="text-sm font-semibold">
            Action
            <input className="field mt-1" value={action} onChange={(e) => setAction(e.target.value)} placeholder="auth.login_failed" />
          </label>
          <label className="text-sm font-semibold">
            Actor ID
            <input className="field mt-1" value={actorId} onChange={(e) => setActorId(e.target.value)} placeholder="user id" />
          </label>
          <label className="text-sm font-semibold">
            Outcome
            <select className="field mt-1" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
              {OUTCOMES.map((o) => (
                <option key={o || "any"} value={o}>
                  {o || "Any"}
                </option>
              ))}
            </select>
          </label>
          <label className="text-sm font-semibold">
            Target type
            <input className="field mt-1" value={targetType} onChange={(e) => setTargetType(e.target.value)} placeholder="order" />
          </label>
          <label className="text-sm font-semibold">
            Target ID
            <input className="field mt-1" value={targetId} onChange={(e) => setTargetId(e.target.value)} />
          </label>
        </div>
        <Button type="button" onClick={() => void search()} disabled={busy === "search"}>
          {busy === "search" ? "Searching…" : "Search"}
        </Button>
        {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
      </Card>

      <div className="grid gap-4 lg:grid-cols-5">
        <Card className="space-y-2 lg:col-span-3">
          <h2 className="font-bold">Events</h2>
          {rows == null && <p className="text-sm text-muted">Run a search to load events.</p>}
          {rows?.length === 0 && <p className="text-sm text-muted">No events match these filters.</p>}
          <ul className="divide-y divide-border">
            {(rows ?? []).map((e) => (
              <li key={e.id}>
                <button
                  type="button"
                  className="flex w-full flex-col gap-0.5 px-1 py-2 text-left text-sm hover:bg-surface"
                  onClick={() => setSelected(e)}
                >
                  <span className="font-semibold">{e.action}</span>
                  <span className="text-xs text-muted">
                    {formatWhen(e.occurredAt)} · {e.outcome}
                    {e.actorId ? ` · ${e.actorId}` : ""}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Card>

        <Card className="space-y-2 lg:col-span-2">
          <h2 className="font-bold">Detail</h2>
          {!selected && <p className="text-sm text-muted">Select an event.</p>}
          {selected && (
            <dl className="space-y-2 text-sm">
              <div>
                <dt className="text-xs text-muted">When</dt>
                <dd>{formatWhen(selected.occurredAt)}</dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Action</dt>
                <dd className="font-semibold">{selected.action}</dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Outcome</dt>
                <dd>
                  <Badge tone={selected.outcome === "success" ? "soft" : selected.outcome === "rate_limited" ? "warn" : "danger"}>
                    {selected.outcome}
                  </Badge>
                </dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Actor</dt>
                <dd>
                  {selected.actorRole ?? "—"} {selected.actorId ?? ""}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Target</dt>
                <dd>
                  {selected.targetType ?? "—"} {selected.targetId ?? ""}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Reason</dt>
                <dd>{selected.reasonCode ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Request ID</dt>
                <dd className="break-all font-mono text-xs">{selected.requestId ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-xs text-muted">Session ID</dt>
                <dd className="break-all font-mono text-xs">{selected.sessionId ?? "—"}</dd>
              </div>
            </dl>
          )}
        </Card>
      </div>
    </div>
  );
}
