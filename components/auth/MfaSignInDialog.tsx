"use client";

import { Button } from "@/components/ui/Button";
import { ApiError } from "@/lib/api/client";
import {
  METHOD_LABEL,
  confirmEnrollAtSignIn,
  enrollEmailAtSignIn,
  enrollTotpAtSignIn,
  sendChallengeCode,
  setMfaChallengeHandler,
  verifyChallenge,
  type MfaChallenge,
  type MfaMethod,
  type SignedIn,
  type TotpSetup,
} from "@/lib/api/mfa";
import { KeyRound, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

type Pending = { challenge: MfaChallenge; resolve: (v: SignedIn) => void; reject: (e: unknown) => void };

/**
 * The second sign-in step (Campus Shield). Mounted once in the root layout; `login()` opens it when
 * the password was right but the account uses, or must set up, two-step verification. No session
 * exists until this step succeeds.
 */
export function MfaSignInDialog() {
  const [pending, setPending] = useState<Pending | null>(null);
  useEffect(
    () => setMfaChallengeHandler((challenge) => new Promise<SignedIn>((resolve, reject) => setPending({ challenge, resolve, reject }))),
    [],
  );
  const cancel = useCallback(() => {
    pending?.reject(new ApiError(401, "Sign-in cancelled. Your password was right; sign in again when you have your code."));
    setPending(null);
  }, [pending]);
  if (!pending) return null;
  const done = (v: SignedIn) => {
    pending.resolve(v);
    setPending(null);
  };
  return (
    <Shell onCancel={cancel}>
      {pending.challenge.enrollRequired ? (
        <Enroll challenge={pending.challenge} onDone={done} onCancel={cancel} />
      ) : (
        <Verify challenge={pending.challenge} onDone={done} onCancel={cancel} />
      )}
    </Shell>
  );
}

function Shell({ children, onCancel }: { children: React.ReactNode; onCancel: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onCancel();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCancel]);
  return (
    <div className="fixed inset-0 z-[85] flex items-end justify-center p-3 sm:items-center" role="dialog" aria-modal="true" aria-labelledby="mfa-title">
      <div className="absolute inset-0 bg-[#07101f]/55" aria-hidden />
      <div className="rise-in relative max-h-[92vh] w-full max-w-md overflow-y-auto rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-raised)]">
        <span className="grid h-10 w-10 place-items-center rounded-full bg-brand-soft text-brand">
          <ShieldCheck aria-hidden className="h-5 w-5" />
        </span>
        {children}
      </div>
    </div>
  );
}

function message(err: unknown) {
  return err instanceof ApiError ? err.message : "Something went wrong. Try again.";
}

function CodeField({ value, onChange, recovery = false }: { value: string; onChange: (v: string) => void; recovery?: boolean }) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => ref.current?.focus(), [recovery]);
  return (
    <label className="mt-4 block text-sm font-semibold">
      {recovery ? "Recovery code" : "6-digit code"}
      <input
        ref={ref}
        className="field mt-1 tracking-[0.3em]"
        inputMode={recovery ? "text" : "numeric"}
        autoComplete="one-time-code"
        required
        maxLength={recovery ? 12 : 7}
        placeholder={recovery ? "xxxxx-xxxxx" : "123456"}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}

function Actions({ busy, label, onCancel, disabled }: { busy: boolean; label: string; onCancel: () => void; disabled?: boolean }) {
  return (
    <div className="mt-5 flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
      <Button type="button" variant="outline" onClick={onCancel}>
        Cancel
      </Button>
      <Button type="submit" disabled={busy || disabled}>
        {busy ? "Checking…" : label}
      </Button>
    </div>
  );
}

// ---------------------------------------------------------------- an account that has MFA
function Verify({ challenge, onDone, onCancel }: { challenge: MfaChallenge; onDone: (v: SignedIn) => void; onCancel: () => void }) {
  const [method, setMethod] = useState<MfaMethod | "recovery">(challenge.preferred ?? challenge.methods[0] ?? "recovery");
  const [sent, setSent] = useState<string | null>(challenge.codeSentTo);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const choices: (MfaMethod | "recovery")[] = [...challenge.methods, ...(challenge.recoveryAvailable ? (["recovery"] as const) : [])];

  async function send(m: "email" | "sms") {
    setBusy(true);
    setError("");
    try {
      await sendChallengeCode(challenge.challengeToken, m);
      setSent(m);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onDone(await verifyChallenge(challenge.challengeToken, method, code));
    } catch (err) {
      setError(message(err));
      if (err instanceof ApiError && (err.code === "mfa_challenge_expired" || err.code === "mfa_locked")) setCode("");
    } finally {
      setBusy(false);
    }
  }

  const where = method === "email" ? challenge.email : method === "sms" ? challenge.smsPhone : null;
  return (
    <form onSubmit={submit}>
      <h2 id="mfa-title" className="mt-3 font-display text-lg font-bold">
        Two-step verification
      </h2>
      <p className="mt-1 text-sm text-muted">
        {method === "totp" && "Enter the 6-digit code from your authenticator app."}
        {(method === "email" || method === "sms") &&
          (sent === method ? `We sent a code to ${where}. It expires in 10 minutes.` : `Send a code to ${where}.`)}
        {method === "recovery" && "Enter one of the recovery codes you saved when you set this up. Each works once."}
      </p>
      {(method === "email" || method === "sms") && (
        <Button type="button" size="sm" variant="outline" className="mt-3" disabled={busy} onClick={() => send(method)}>
          {sent === method ? "Send a new code" : "Send code"}
        </Button>
      )}
      <CodeField value={code} onChange={setCode} recovery={method === "recovery"} />
      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}
      {choices.length > 1 && (
        <div className="mt-4 text-xs text-muted">
          Use another way:{" "}
          {choices
            .filter((m) => m !== method)
            .map((m, i) => (
              <span key={m}>
                {i > 0 && " · "}
                <button
                  type="button"
                  className="font-semibold text-brand hover:underline"
                  onClick={() => {
                    setMethod(m);
                    setCode("");
                    setError("");
                  }}
                >
                  {METHOD_LABEL[m]}
                </button>
              </span>
            ))}
        </div>
      )}
      <p className="mt-3 text-xs text-muted">Lost access to every method? Contact J Eats support; an administrator can reset it after checking who you are.</p>
      <Actions busy={busy} label="Verify" onCancel={onCancel} disabled={!code.trim()} />
    </form>
  );
}

// ---------------------------------------------------------------- admin and cafeteria accounts set it up first
function Enroll({ challenge, onDone, onCancel }: { challenge: MfaChallenge; onDone: (v: SignedIn) => void; onCancel: () => void }) {
  const [method, setMethod] = useState<"totp" | "email" | null>(null);
  const [setup, setSetup] = useState<TotpSetup | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [finished, setFinished] = useState<(SignedIn & { recoveryCodes: string[] }) | null>(null);

  async function choose(m: "totp" | "email") {
    setBusy(true);
    setError("");
    try {
      if (m === "totp") setSetup(await enrollTotpAtSignIn(challenge.challengeToken));
      else await enrollEmailAtSignIn(challenge.challengeToken);
      setMethod(m);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!method) return;
    setBusy(true);
    setError("");
    try {
      setFinished(await confirmEnrollAtSignIn(challenge.challengeToken, method, code));
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  if (finished) {
    const { recoveryCodes, ...signedIn } = finished;
    return <RecoveryCodes codes={recoveryCodes} onDone={() => onDone(signedIn)} />;
  }

  return (
    <form onSubmit={submit}>
      <h2 id="mfa-title" className="mt-3 font-display text-lg font-bold">
        Set up two-step verification
      </h2>
      <p className="mt-1 text-sm text-muted">
        {challenge.user.role === "admin" ? "Administrator" : "Cafeteria"} accounts need a second step at sign-in, so a stolen password alone can&apos;t open
        them. Choose one way now; you can add another later under Profile &gt; Security.
      </p>
      {!method && (
        <div className="mt-4 grid gap-2">
          <Button type="button" variant="outline" disabled={busy} onClick={() => choose("totp")}>
            <KeyRound aria-hidden className="h-4 w-4" /> Authenticator app (recommended)
          </Button>
          <Button type="button" variant="outline" disabled={busy} onClick={() => choose("email")}>
            Email codes to {challenge.email}
          </Button>
        </div>
      )}
      {method === "totp" && setup && <TotpInstructions setup={setup} />}
      {method === "email" && <p className="mt-3 text-sm">We sent a code to {challenge.email}. It expires in 10 minutes.</p>}
      {method && <CodeField value={code} onChange={setCode} />}
      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}
      <Actions busy={busy} label="Turn on and sign in" onCancel={onCancel} disabled={!method || !code.trim()} />
    </form>
  );
}

export function TotpInstructions({ setup }: { setup: TotpSetup }) {
  const grouped = setup.secret.replace(/(.{4})/g, "$1 ").trim();
  return (
    <div className="mt-4 rounded-xl border border-border p-3 text-sm">
      <p>Scan this with Google Authenticator, Microsoft Authenticator or a similar app, then enter the code it shows.</p>
      {/* eslint-disable-next-line @next/next/no-img-element -- a data: URI made by the API, not a remote image */}
      <img src={setup.qrSvg} alt="QR code for your authenticator app" className="mx-auto mt-3 h-44 w-44 rounded-lg bg-white p-2" />
      <p className="mt-2 text-xs text-muted">
        Can&apos;t scan? Enter this key: <code className="select-all break-all font-mono text-[13px] text-text">{grouped}</code>
      </p>
    </div>
  );
}

export function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const [saved, setSaved] = useState(false);
  return (
    <div>
      <h2 id="mfa-title" className="mt-3 font-display text-lg font-bold">
        Save your recovery codes
      </h2>
      <p className="mt-1 text-sm text-muted">
        If you lose your phone or can&apos;t get a code, each of these signs you in once. Keep them somewhere safe; J Eats will not show them again.
      </p>
      <ul className="mt-3 grid grid-cols-2 gap-1.5 rounded-xl border border-border p-3 font-mono text-sm">
        {codes.map((c) => (
          <li key={c} className="select-all">
            {c}
          </li>
        ))}
      </ul>
      <div className="mt-3 flex gap-2">
        <Button type="button" size="sm" variant="outline" onClick={() => void navigator.clipboard?.writeText(codes.join("\n"))}>
          Copy
        </Button>
      </div>
      <label className="mt-4 flex items-center gap-2 text-sm">
        <input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} /> I&apos;ve saved these codes
      </label>
      <div className="mt-5 flex justify-end">
        <Button type="button" disabled={!saved} onClick={onDone}>
          Continue
        </Button>
      </div>
    </div>
  );
}
