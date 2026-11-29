"use client";

import { AuthShell } from "@/components/layout/AuthShell";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { resetPassword } from "@/lib/api/auth";
import { useAction } from "@/lib/hooks/useApi";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

/** Opened from the reset email: /reset-password?token=... */
function ResetPassword() {
  const token = useSearchParams().get("token") ?? "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [done, setDone] = useState(false);
  const { busy, error, run, setError } = useAction();

  if (!token) {
    return (
      <Card className="p-8">
        <h1 className="text-3xl font-bold tracking-tight">This reset link is incomplete.</h1>
        <p className="mt-3 text-sm text-muted">Open the link from your email again, or ask for a new one.</p>
        <Link href="/forgot-password" className="mt-6 inline-block">
          <Button variant="soft">Ask for a new link</Button>
        </Link>
      </Card>
    );
  }

  return (
    <Card className="p-8">
      <h1 className="text-3xl font-bold tracking-tight">Choose a new password.</h1>
      {done ? (
        <>
          <p className="note-ok mt-4 rounded-xl px-3 py-2 text-sm">
            Your password was changed, and you were signed out everywhere. Sign in with your new password.
          </p>
          <Link href="/login" className="mt-6 inline-block">
            <Button>Go to login</Button>
          </Link>
        </>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (password !== confirm) {
              setError("The two passwords don't match.");
              return;
            }
            void run("reset", () => resetPassword(token, password)).then((r) => r && setDone(true));
          }}
        >
          <label className="mt-6 block text-sm font-semibold">
            New password
            <input className="field mt-1" type="password" required minLength={6} maxLength={128} autoComplete="new-password"
              value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          <label className="mt-3 block text-sm font-semibold">
            Type it again
            <input className="field mt-1" type="password" required minLength={6} maxLength={128} autoComplete="new-password"
              value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          </label>
          <Button className="mt-4" type="submit" disabled={busy === "reset"}>
            {busy === "reset" ? "Saving…" : "Save new password"}
          </Button>
        </form>
      )}
      {error && (
        <p className="note-danger mt-4 rounded-xl px-3 py-2 text-sm">
          {error}{" "}
          <Link href="/forgot-password" className="font-semibold underline">Ask for a new link</Link>
        </p>
      )}
    </Card>
  );
}

export default function ResetPasswordPage() {
  return (
    <AuthShell>
      <Suspense fallback={<Card className="p-8 text-sm text-muted">Loading…</Card>}>
        <ResetPassword />
      </Suspense>
    </AuthShell>
  );
}
