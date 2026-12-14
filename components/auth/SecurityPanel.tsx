"use client";

import { MfaSettings } from "@/components/auth/MfaSettings";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Panel";
import { useSignOut } from "@/components/layout/AccountMenu";
import { ApiError } from "@/lib/api/client";
import { endOtherSessions, endSession, listSessions, logoutEverywhere, type DeviceSession } from "@/lib/api/security";
import { useApi } from "@/lib/hooks/useApi";
import { useNotifyStore } from "@/lib/stores/notifications";
import { Laptop, ShieldCheck, Smartphone } from "lucide-react";
import { useState } from "react";

function ago(iso: string) {
  const min = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60_000));
  if (min < 1) return "active now";
  if (min < 60) return `${min} min ago`;
  const h = Math.round(min / 60);
  return h < 24 ? `${h} h ago` : new Date(iso).toLocaleDateString();
}

const isPhone = (device: string) => /Android|iPhone|iPad|iOS/.test(device);

/**
 * Profile > Security (Campus Shield): the devices signed in to this account, with sign-out for one
 * device, all others or all. Shows the browser, system and a coarse network only, never a token.
 * `children` is where the two-step verification section goes.
 */
export function SecurityPanel({ children }: { children?: React.ReactNode }) {
  const { data: sessions, error, reload } = useApi(listSessions, [], 60_000);
  const [busy, setBusy] = useState("");
  const toast = useNotifyStore((s) => s.push);
  const signOut = useSignOut();

  async function run(key: string, fn: () => Promise<unknown>, done: string) {
    setBusy(key);
    try {
      await fn();
      toast(done, "");
      await reload();
    } catch (err) {
      toast("Couldn't do that", err instanceof ApiError ? err.message : "Try again.");
    } finally {
      setBusy("");
    }
  }

  const others = (sessions ?? []).filter((s) => !s.current);

  return (
    <Panel id="security" title="Security" description="Where your account is signed in. Sign out any device you don't recognise, then change your password." icon={ShieldCheck}>
      {children ?? <MfaSettings />}
      <h3 className="text-sm font-semibold">Signed-in devices</h3>
      {error && <p className="mt-2 text-sm text-danger">{error}</p>}
      <ul className="mt-2 divide-y divide-border rounded-xl border border-border">
        {(sessions ?? []).map((s: DeviceSession) => {
          const Icon = isPhone(s.device) ? Smartphone : Laptop;
          return (
            <li key={s.id} className="flex items-center gap-3 p-3">
              <Icon aria-hidden className="h-5 w-5 shrink-0 text-muted" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold">
                  {s.device}
                  {s.current && <span className="ml-2 rounded-full bg-brand-soft px-2 py-0.5 text-[11px] font-semibold text-brand">This device</span>}
                </p>
                <p className="text-xs text-muted">
                  {s.network ? `Network ${s.network} · ` : ""}
                  {s.current ? "active now" : `last active ${ago(s.lastSeenAt)}`} · signed in {new Date(s.createdAt).toLocaleString()}
                  {s.mfa ? " · two-step verified" : ""}
                </p>
              </div>
              {!s.current && (
                <Button size="sm" variant="outline" disabled={busy !== ""} onClick={() => run(s.id, () => endSession(s.id), `Signed out ${s.device}`)}>
                  Sign out
                </Button>
              )}
            </li>
          );
        })}
        {sessions && sessions.length === 0 && <li className="p-3 text-sm text-muted">No active sessions.</li>}
      </ul>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" variant="outline" disabled={busy !== "" || others.length === 0} onClick={() => run("others", endOtherSessions, "Signed out on your other devices")}>
          Sign out other devices
        </Button>
        <Button
          size="sm"
          variant="danger"
          disabled={busy !== ""}
          onClick={async () => {
            setBusy("all");
            try {
              await logoutEverywhere();
            } catch {
              // signing out locally still happens
            }
            await signOut();
          }}
        >
          Sign out everywhere
        </Button>
      </div>
    </Panel>
  );
}
