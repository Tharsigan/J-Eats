"use client";

import { RoleLoginForm } from "@/components/auth/RoleLoginForm";
import { DEMO_PASSWORD, login } from "@/lib/api/auth";
import { ApiError, anyLive, showDemoLogins } from "@/lib/api/client";
import { ROLE_HOME } from "@/lib/rbac";
import { useAuthStore } from "@/lib/stores/auth";
import { LockKeyhole } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

export default function AdminLoginPage() {
  const router = useRouter();
  const setSession = useAuthStore((s) => s.setSession);
  const [identifier, setIdentifier] = useState("admin@jeats.lk");
  const [password, setPassword] = useState(showDemoLogins() ? DEMO_PASSWORD : "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit() {
    setBusy(true);
    setError("");
    try {
      const { user, token } = await login({ role: "admin", identifier, password });
      setSession(user, token);
      router.push(ROLE_HOME.admin);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to log in. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
      <RoleLoginForm
        role="admin"
        title="Administrator login"
        subtitle="Authorised campus operations access only."
        identifierLabel="Admin email"
        identifierPlaceholder="admin@jeats.lk"
        identifier={identifier}
        onIdentifierChange={setIdentifier}
        password={password}
        onPasswordChange={(value) => {
          setPassword(value);
          setError("");
        }}
        error={error}
        busy={busy}
        onSubmit={submit}
        extraNote={
          <p className="flex items-start gap-2">
            <LockKeyhole aria-hidden className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--auth-ink-faint)]" />
            <span>
              Administrator accounts are provisioned internally. There is no public registration.
              {showDemoLogins() && <> Demo · `admin@jeats.lk` · {anyLive() ? `password ${DEMO_PASSWORD}` : "any password with 6+ characters"}.</>}
            </span>
          </p>
        }
      />
  );
}
