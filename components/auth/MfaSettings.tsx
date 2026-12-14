"use client";

import { RecoveryCodes, TotpInstructions } from "@/components/auth/MfaSignInDialog";
import { Button } from "@/components/ui/Button";
import { ApiError } from "@/lib/api/client";
import {
  METHOD_LABEL,
  confirmMethod,
  getMfaStatus,
  newRecoveryCodes,
  setPreferredMethod,
  startEmailCodes,
  startSmsCodes,
  startTotp,
  turnOffMethod,
  type MfaMethod,
  type TotpSetup,
} from "@/lib/api/mfa";
import { useApi } from "@/lib/hooks/useApi";
import { useNotifyStore } from "@/lib/stores/notifications";
import { useState } from "react";

type Setup = { method: MfaMethod; setupId: string; totp?: TotpSetup };

/**
 * Profile > Security > Two-step verification (Campus Shield). Turning a method off, replacing the
 * app and new recovery codes ask for the password (and a code) again through the ReauthDialog.
 */
export function MfaSettings() {
  const { data: status, reload, loading } = useApi(getMfaStatus, [], 120_000);
  const toast = useNotifyStore((s) => s.push);
  const [setup, setSetup] = useState<Setup | null>(null);
  const [code, setCode] = useState("");
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);

  async function run(fn: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }

  if (loading && !status) return null;
  if (!status) {
    return (
      <section className="mb-5">
        <h3 className="text-sm font-semibold">Two-step verification</h3>
        <p className="mt-1 text-sm text-muted">Available when J Eats is connected to its server. The browser demo has no second step.</p>
      </section>
    );
  }

  if (codes) {
    return (
      <section className="mb-5 rounded-xl border border-border p-4">
        <RecoveryCodes codes={codes} onDone={() => setCodes(null)} />
      </section>
    );
  }

  const on = (Object.keys(status.methods) as MfaMethod[]).filter((m) => status.methods[m]);
  const start = (method: MfaMethod) =>
    run(async () => {
      const res = method === "totp" ? await startTotp() : method === "email" ? await startEmailCodes() : await startSmsCodes(phone);
      setSetup({ method, setupId: res.setupId, totp: method === "totp" ? (res as TotpSetup & { setupId: string }) : undefined });
      setCode("");
    });

  return (
    <section className="mb-5">
      <h3 className="text-sm font-semibold">Two-step verification</h3>
      <p className="mt-1 text-sm text-muted">
        {status.enabled
          ? `On. Signing in asks for a code as well as your password. ${status.recoveryCodesLeft} recovery code${status.recoveryCodesLeft === 1 ? "" : "s"} left.`
          : status.required
            ? "Your account needs this. You'll be asked to set it up at your next sign-in."
            : "Off. Turn it on so a stolen password alone can't open your account."}
      </p>

      <ul className="mt-3 divide-y divide-border rounded-xl border border-border">
        {(["totp", "email", "sms"] as MfaMethod[])
          .filter((m) => m !== "sms" || status.smsAvailable || status.methods.sms)
          .map((m) => (
            <li key={m} className="flex flex-wrap items-center gap-3 p-3">
              <div className="min-w-0 flex-1">
                <p className="text-sm font-semibold">
                  {METHOD_LABEL[m]}
                  {status.methods[m] && <span className="ml-2 rounded-full bg-brand-soft px-2 py-0.5 text-[11px] font-semibold text-brand">On</span>}
                  {status.preferred === m && on.length > 1 && <span className="ml-1 text-xs font-normal text-muted">(asked first)</span>}
                </p>
                <p className="text-xs text-muted">
                  {m === "totp" && "Codes from Google Authenticator, Microsoft Authenticator or a similar app. Works offline."}
                  {m === "email" && `A code sent to ${status.email}.`}
                  {m === "sms" && `A code texted to ${status.smsPhone ?? "your mobile"}. Never the only way in: keep the app or email on too.`}
                </p>
              </div>
              {status.methods[m] ? (
                <div className="flex gap-2">
                  {status.preferred !== m && on.length > 1 && (
                    <Button size="sm" variant="ghost" disabled={busy} onClick={() => run(async () => { await setPreferredMethod(m); await reload(); })}>
                      Ask first
                    </Button>
                  )}
                  {m === "totp" && (
                    <Button size="sm" variant="outline" disabled={busy} onClick={() => start("totp")}>
                      Replace app
                    </Button>
                  )}
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        await turnOffMethod(m);
                        toast(`${METHOD_LABEL[m]} turned off`, "");
                        await reload();
                      })
                    }
                  >
                    Turn off
                  </Button>
                </div>
              ) : (
                <Button size="sm" variant="soft" disabled={busy || (m === "sms" && !phone && !status.smsPhone)} onClick={() => start(m)}>
                  Turn on
                </Button>
              )}
              {m === "sms" && !status.methods.sms && (
                <input
                  className="field mt-1 w-full"
                  inputMode="tel"
                  autoComplete="tel"
                  placeholder="Mobile number, e.g. 077 123 4567"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                />
              )}
            </li>
          ))}
      </ul>

      {setup && (
        <form
          className="mt-3 rounded-xl border border-border p-3"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              const res = await confirmMethod(setup.method, setup.setupId, code);
              setSetup(null);
              toast(`${METHOD_LABEL[setup.method]} turned on`, "");
              if (res.recoveryCodes) setCodes(res.recoveryCodes);
              await reload();
            });
          }}
        >
          {setup.totp ? <TotpInstructions setup={setup.totp} /> : <p className="text-sm">We sent a code. It expires in 10 minutes.</p>}
          <label className="mt-3 block text-sm font-semibold">
            6-digit code
            <input className="field mt-1 tracking-[0.3em]" inputMode="numeric" autoComplete="one-time-code" required maxLength={7} value={code} onChange={(e) => setCode(e.target.value)} />
          </label>
          <div className="mt-3 flex justify-end gap-2">
            <Button type="button" size="sm" variant="outline" onClick={() => setSetup(null)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" disabled={busy || !code.trim()}>
              Confirm
            </Button>
          </div>
        </form>
      )}

      {status.enabled && (
        <Button
          size="sm"
          variant="ghost"
          className="mt-2"
          disabled={busy}
          onClick={() =>
            run(async () => {
              setCodes((await newRecoveryCodes()).recoveryCodes);
              await reload();
            })
          }
        >
          Make new recovery codes
        </Button>
      )}
      {error && (
        <p role="alert" className="mt-2 text-sm text-danger">
          {error}
        </p>
      )}
    </section>
  );
}
