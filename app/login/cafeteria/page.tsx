"use client";

import { DemoNote, LoginFooterLink, RoleLoginForm } from "@/components/auth/RoleLoginForm";
import { DEMO_PASSWORD, login } from "@/lib/api/auth";
import { ApiError, anyLive, showDemoLogins } from "@/lib/api/client";
import { ROLE_HOME } from "@/lib/rbac";
import { useAuthStore } from "@/lib/stores/auth";
import { useRouter } from "next/navigation";
import { useState } from "react";

export default function CafeteriaLoginPage() {
  const router = useRouter();
  const setSession = useAuthStore((s) => s.setSession);
  const [identifier, setIdentifier] = useState("opencanteen");
  const [password, setPassword] = useState(showDemoLogins() ? DEMO_PASSWORD : "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit() {
    setBusy(true);
    setError("");
    try {
      const { user, token } = await login({ role: "cafeteria", identifier, password });
      setSession(user, token);
      router.push(ROLE_HOME.cafeteria);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unable to log in. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
      <RoleLoginForm
        role="cafeteria"
        title="Cafeteria login"
        subtitle="Sign in to manage your stall, menu and pickup queue."
        identifierLabel="Email or stall ID"
        identifierPlaceholder="opencanteen"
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
        footer={
          <>
            <LoginFooterLink prompt="New stall?" href="/register/cafeteria" label="Register cafeteria" />
            {showDemoLogins() && (
              <DemoNote>
                Canteens · username `opencanteen` (Open Canteen), `raahulacanteen`, `aluthkalekade`, `gymcanteen`, `skycanteen`, `wallacanteen`, `suziko`, `greencafe`, `grindcafe` (StartupHub Grind Cafe), `helabojuna` (Hela Bojuna Canteen) · pending `lawn.stall@sjp.ac.lk` · {anyLive() ? `password ${DEMO_PASSWORD}` : "any password with 6+ characters"}.
              </DemoNote>
            )}
          </>
        }
      />
  );
}
