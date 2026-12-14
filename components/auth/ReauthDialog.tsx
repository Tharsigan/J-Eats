"use client";

import { Button } from "@/components/ui/Button";
import { ApiError, setReauthHandler } from "@/lib/api/client";
import { reauthenticate } from "@/lib/api/security";
import { ShieldCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";

type Pending = { resolve: (ok: boolean) => void };

/**
 * "Confirm it's you": shown when a sensitive action (payouts, refunds, suspensions, settings,
 * withdrawals) needs the password again (Campus Shield). Mounted once in the root layout; the
 * API client opens it and repeats the request after a correct password.
 */
export function ReauthDialog() {
  const [pending, setPending] = useState<Pending | null>(null);
  const [needsCode, setNeedsCode] = useState(false);
  useEffect(
    () =>
      setReauthHandler(
        () =>
          new Promise<boolean>((resolve) => {
            setNeedsCode(false);
            setPending({ resolve });
          }),
      ),
    [],
  );
  if (!pending) return null;
  return (
    <Dialog
      needsCode={needsCode}
      onNeedsCode={() => setNeedsCode(true)}
      onDone={(ok) => {
        pending.resolve(ok);
        setPending(null);
      }}
    />
  );
}

function Dialog({ needsCode, onNeedsCode, onDone }: { needsCode: boolean; onNeedsCode: () => void; onDone: (ok: boolean) => void }) {
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    input.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onDone(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onDone]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await reauthenticate(password, needsCode ? code : undefined);
      onDone(true);
    } catch (err) {
      if (err instanceof ApiError && err.code === "mfa_code_required") {
        // First time: "We sent a code to your email" (email/SMS-only accounts) or the app prompt.
        setError(needsCode ? err.message : /sent a code/.test(err.message) ? err.message : "");
        onNeedsCode();
      } else {
        setError(err instanceof ApiError ? err.message : "Something went wrong. Try again.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-[80] flex items-end justify-center p-3 sm:items-center" role="dialog" aria-modal="true" aria-labelledby="reauth-title">
      <button type="button" aria-label="Cancel" className="absolute inset-0 bg-[#07101f]/50" onClick={() => onDone(false)} />
      <form onSubmit={submit} className="rise-in relative w-full max-w-sm rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-raised)]">
        <span className="grid h-10 w-10 place-items-center rounded-full bg-brand-soft text-brand">
          <ShieldCheck aria-hidden className="h-5 w-5" />
        </span>
        <h2 id="reauth-title" className="mt-3 font-display text-lg font-bold">
          Confirm it&apos;s you
        </h2>
        <p className="mt-1 text-sm text-muted">This action changes money or accounts, so enter your password again. You won&apos;t be asked again for 10 minutes on this device.</p>
        <label className="mt-4 block text-sm font-semibold">
          Password
          <input ref={input} className="field mt-1" type="password" autoComplete="current-password" required maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {needsCode && (
          <label className="mt-3 block text-sm font-semibold">
            Verification code
            <input className="field mt-1 tracking-[0.3em]" inputMode="numeric" autoComplete="one-time-code" required pattern="[0-9 ]{6,7}|[A-Za-z0-9-]{8,12}" maxLength={12} value={code} onChange={(e) => setCode(e.target.value)} />
            <span className="mt-1 block text-xs font-normal text-muted">From your authenticator app or the code we sent you, or a recovery code.</span>
          </label>
        )}
        {error && (
          <p role="alert" className="mt-3 text-sm text-danger">
            {error}
          </p>
        )}
        <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
          <Button type="button" variant="outline" onClick={() => onDone(false)}>
            Cancel
          </Button>
          <Button type="submit" disabled={busy || !password}>
            {busy ? "Checking…" : "Confirm"}
          </Button>
        </div>
      </form>
    </div>
  );
}
