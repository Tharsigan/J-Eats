"use client";

import { AuthShell } from "@/components/layout/AuthShell";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { resendVerification, verifyEmail } from "@/lib/api/auth";
import { useAction } from "@/lib/hooks/useApi";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

/** Opened from the confirmation email: /verify-email?token=... Without a token it offers a new link. */
function VerifyEmail() {
  const token = useSearchParams().get("token") ?? "";
  const [state, setState] = useState<"checking" | "done" | "failed" | "idle">(token ? "checking" : "idle");
  const [problem, setProblem] = useState("");
  const [email, setEmail] = useState("");
  const started = useRef(false);
  const resend = useAction();

  useEffect(() => {
    if (!token || started.current) return;
    started.current = true;
    verifyEmail(token)
      .then(() => setState("done"))
      .catch((err: unknown) => {
        setProblem(err instanceof Error ? err.message : "Something went wrong.");
        setState("failed");
      });
  }, [token]);

  return (
    <Card className="p-8">
      {state === "checking" && <p className="text-sm text-muted">Confirming your email…</p>}
      {state === "done" && (
        <>
          <Badge tone="brand">Email confirmed</Badge>
          <h1 className="mt-4 text-3xl font-bold tracking-tight">Thanks, your email is confirmed.</h1>
          <p className="mt-3 text-sm text-muted">
            An administrator will now review your documents. You can sign in once they approve your account.
          </p>
          <Link href="/login" className="mt-6 inline-block">
            <Button variant="soft">Back to login</Button>
          </Link>
        </>
      )}
      {(state === "failed" || state === "idle") && (
        <>
          <h1 className="text-3xl font-bold tracking-tight">Confirm your email.</h1>
          {state === "failed" && <p className="note-danger mt-4 rounded-xl px-3 py-2 text-sm">{problem}</p>}
          <p className="mt-3 text-sm text-muted">Enter the email you registered with and we&apos;ll send a new confirmation link.</p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void resend.run(
                "send",
                () => resendVerification(email),
                `If ${email} is waiting for confirmation, a new link is on its way. Check your inbox and spam folder.`,
              );
            }}
          >
            <label className="mt-6 block text-sm font-semibold">
              Email
              <input className="field mt-1" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <Button className="mt-4" type="submit" disabled={resend.busy === "send"}>
              {resend.busy === "send" ? "Sending…" : "Send a new link"}
            </Button>
          </form>
          {resend.message && <p className="note-ok mt-4 rounded-xl px-3 py-2 text-sm">{resend.message}</p>}
          {resend.error && <p className="note-danger mt-4 rounded-xl px-3 py-2 text-sm">{resend.error}</p>}
          <Link href="/login" className="mt-6 block text-sm font-semibold">
            Back to login →
          </Link>
        </>
      )}
    </Card>
  );
}

export default function VerifyEmailPage() {
  return (
    <AuthShell>
      <Suspense fallback={<Card className="p-8 text-sm text-muted">Loading…</Card>}>
        <VerifyEmail />
      </Suspense>
    </AuthShell>
  );
}
