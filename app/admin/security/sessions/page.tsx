"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import {
  getUserMfaAdmin,
  listUserSessionsAdmin,
  revokeAllUserSessionsAdmin,
  revokeUserSessionAdmin,
  type AdminMfaStatus,
  type AdminSessionRow,
} from "@/lib/api/adminSecurity";
import { adminResetMfa } from "@/lib/api/mfa";
import { useAction } from "@/lib/hooks/useApi";
import { formatWhen } from "@/lib/utils";
import { useState } from "react";

export default function SecuritySessionsPage() {
  const [userId, setUserId] = useState("");
  const [sessions, setSessions] = useState<AdminSessionRow[] | null>(null);
  const [mfa, setMfa] = useState<AdminMfaStatus | null>(null);
  const { busy, error, message, run } = useAction();

  async function load() {
    const id = userId.trim();
    if (!id) return;
    await run("load", async () => {
      const [s, m] = await Promise.all([listUserSessionsAdmin(id), getUserMfaAdmin(id)]);
      setSessions(s.sessions);
      setMfa(m);
      return true;
    });
  }

  async function revokeOne(id: string) {
    if (!window.confirm("Revoke this device session? The person will need to sign in again on that device.")) return;
    const ok = await run(`rev-${id}`, () => revokeUserSessionAdmin(id), "Session revoked.");
    if (ok) void load();
  }

  async function revokeAll() {
    const id = userId.trim();
    if (!id) return;
    if (!window.confirm("Revoke all sessions for this account? Confirm again that this is intentional.")) return;
    const ok = await run("rev-all", () => revokeAllUserSessionsAdmin(id), "All sessions revoked.");
    if (ok) void load();
  }

  async function resetMfa() {
    const id = userId.trim();
    if (!id) return;
    if (!window.confirm("Reset two-step verification for this account? They must set it up again. Admin and cafeteria accounts still require MFA.")) return;
    const ok = await run("mfa-reset", () => adminResetMfa(id), "MFA reset.");
    if (ok) void load();
  }

  return (
    <div className="space-y-4">
      <PageIntro
        crumb="Admin / Security Centre / Sessions"
        title="Sessions and MFA."
        subtitle="Look up an account by internal user ID. Revoking sessions and resetting MFA asks you to confirm your password again. Tokens are never shown."
      />

      <Card className="flex flex-wrap items-end gap-3">
        <label className="min-w-[16rem] flex-1 text-sm font-semibold">
          User ID
          <input className="field mt-1" value={userId} onChange={(e) => setUserId(e.target.value)} placeholder="Paste users.id" />
        </label>
        <Button type="button" onClick={() => void load()} disabled={busy === "load" || !userId.trim()}>
          {busy === "load" ? "Loading…" : "Load"}
        </Button>
      </Card>

      {(error || message) && (
        <p className={`rounded-xl px-3 py-2 text-sm ${error ? "note-danger" : "note-ok"}`}>{error || message}</p>
      )}

      {mfa && (
        <Card className="space-y-2">
          <h2 className="font-bold">MFA status · {mfa.name}</h2>
          <p className="text-sm text-muted">
            {mfa.role} · account {mfa.status}
            {mfa.required ? " · MFA required for this role" : ""}
          </p>
          <div className="flex flex-wrap gap-2">
            <Badge tone={mfa.enabled ? "soft" : "warn"}>{mfa.enabled ? "MFA on" : "MFA off"}</Badge>
            {(mfa.methods ?? []).map((m) => (
              <Badge key={m} tone="muted">
                {m}
              </Badge>
            ))}
            {mfa.enabled && (
              <Badge tone="muted">{mfa.recoveryCodesRemaining} recovery left</Badge>
            )}
          </div>
          <Button size="sm" variant="outline" disabled={!!busy} onClick={() => void resetMfa()}>
            Reset MFA
          </Button>
        </Card>
      )}

      {sessions && (
        <Card className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-bold">Active sessions ({sessions.length})</h2>
            <Button size="sm" variant="outline" disabled={!!busy || sessions.length === 0} onClick={() => void revokeAll()}>
              Revoke all
            </Button>
          </div>
          {sessions.length === 0 && <p className="text-sm text-muted">No active sessions for this account.</p>}
          <ul className="space-y-2">
            {sessions.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border px-3 py-2 text-sm">
                <div>
                  <p className="font-semibold">{s.device}</p>
                  <p className="text-xs text-muted">
                    {s.network ?? "network unknown"} · last {formatWhen(s.lastSeenAt)} · expires {formatWhen(s.expiresAt)}
                    {s.mfa ? " · MFA" : ""}
                  </p>
                </div>
                <Button size="sm" variant="outline" disabled={!!busy} onClick={() => void revokeOne(s.id)}>
                  Revoke
                </Button>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
