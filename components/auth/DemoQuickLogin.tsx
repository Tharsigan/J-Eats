"use client";

import { loginAsRole } from "@/lib/api/auth";
import { showDemoLogins } from "@/lib/api/client";
import { ROLE_HOME } from "@/lib/rbac";
import { useAuthStore } from "@/lib/stores/auth";
import type { Role } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Bike, LoaderCircle, ShieldCheck, Sparkles, Store, UtensilsCrossed, type LucideIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

const ROLES: { role: Role; tone: string; label: string; who: string; icon: LucideIcon }[] = [
  { role: "customer", tone: "customer", label: "Customer", who: "Mira Sen · student", icon: UtensilsCrossed },
  { role: "cafeteria", tone: "cafeteria", label: "Cafeteria", who: "Open Canteen", icon: Store },
  { role: "courier", tone: "rider", label: "Rider", who: "Ari Perera", icon: Bike },
  { role: "admin", tone: "admin", label: "Admin", who: "J Eats Admin", icon: ShieldCheck },
];

/** One-click sign-in with the seeded demo accounts (mock mode only). */
export function DemoQuickLogin({ redirect }: { redirect?: Partial<Record<Role, string>> }) {
  const router = useRouter();
  const setSession = useAuthStore((s) => s.setSession);
  const [busy, setBusy] = useState<Role | null>(null);
  const [error, setError] = useState("");

  async function go(role: Role) {
    setBusy(role);
    setError("");
    try {
      const { user, token } = await loginAsRole(role);
      setSession(user, token);
      router.push(redirect?.[role] ?? ROLE_HOME[role]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in.");
      setBusy(null);
    }
  }

  if (!showDemoLogins()) return null;
  return (
    <section className="auth-enter auth-enter-4 mt-7" aria-label="Quick demo sign-in">
      <div className="flex items-center gap-3 text-[var(--auth-ink-faint)]">
        <span className="h-px flex-1 bg-[var(--auth-line)]" />
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold">
          <Sparkles className="h-3.5 w-3.5 text-[var(--auth-gold)]" />
          Quick demo sign-in
        </span>
        <span className="h-px flex-1 bg-[var(--auth-line)]" />
      </div>
      <p className="mt-2 text-center text-xs text-[var(--auth-ink-faint)]">
        One click, no password needed. Or open a role above and use any 6+ character password.
      </p>
      <div className="mt-3 grid grid-cols-2 gap-2">
        {ROLES.map((r) => {
          const Icon = r.icon;
          return (
            <button
              key={r.role}
              type="button"
              data-tone={r.tone}
              disabled={busy !== null}
              onClick={() => void go(r.role)}
              className={cn(
                "group flex items-center gap-2.5 rounded-xl border border-[var(--auth-line)] bg-[var(--auth-card)] px-3 py-2.5 text-left transition-[border-color,transform,box-shadow] duration-200",
                "hover:-translate-y-0.5 hover:border-[color-mix(in_srgb,var(--tone)_40%,transparent)] hover:shadow-[var(--auth-shadow)] disabled:pointer-events-none disabled:opacity-60",
              )}
            >
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-[var(--tone-soft)] text-[var(--tone)]">
                {busy === r.role ? <LoaderCircle className="auth-spin h-4 w-4" /> : <Icon className="h-4 w-4" />}
              </span>
              <span className="min-w-0">
                <span className="block truncate text-[13px] font-semibold text-[var(--auth-ink)]">
                  {busy === r.role ? "Signing in…" : `${r.label} demo`}
                </span>
                <span className="block truncate text-[11px] text-[var(--auth-ink-faint)]">{r.who}</span>
              </span>
            </button>
          );
        })}
      </div>
      {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
    </section>
  );
}
