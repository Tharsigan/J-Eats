"use client";

import { loginAsRole, resendVerification } from "@/lib/api/auth";
import { isLive, showDemoLogins } from "@/lib/api/client";
import { useAction } from "@/lib/hooks/useApi";
import { useAuthStore } from "@/lib/stores/auth";
import { cn } from "@/lib/utils";
import { ArrowLeft, ArrowRight, Check, FileCheck2, Hourglass, MailCheck, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

export function PendingVerification({
  title = "Pending Admin Verification",
  loginHref,
  email,
}: {
  title?: string;
  loginHref: string;
  /** The address just registered; with the live API a confirmation link is emailed to it. */
  email?: string;
}) {
  const router = useRouter();
  const setSession = useAuthStore((s) => s.setSession);
  const [busy, setBusy] = useState(false);
  const resend = useAction();
  const emailStep = isLive("registration") && Boolean(email);

  async function reviewAsAdmin() {
    setBusy(true);
    const { user, token } = await loginAsRole("admin");
    setSession(user, token);
    router.push("/admin/approvals");
  }

  const timeline = [
    { icon: FileCheck2, label: "Application and documents received", state: "done" as const },
    ...(emailStep ? [{ icon: MailCheck, label: "Confirm your email address", state: "current" as const }] : []),
    { icon: ShieldCheck, label: "Administrator reviews your documents", state: emailStep ? ("next" as const) : ("current" as const) },
    { icon: Check, label: "Sign in and start using J Eats", state: "next" as const },
  ];

  return (
    <div className="auth-enter">
      <div className="relative w-fit">
        <span aria-hidden className="absolute inset-0 animate-ping rounded-2xl bg-[var(--auth-gold)] opacity-20 [animation-duration:2.4s]" />
        <span className="relative grid h-14 w-14 place-items-center rounded-2xl bg-[color-mix(in_srgb,var(--auth-gold)_24%,var(--auth-card))] text-[#8a6a1c] ring-1 ring-[color-mix(in_srgb,var(--auth-gold)_45%,transparent)] dark:text-[#e3c473]">
          <Hourglass className="h-6 w-6" />
        </span>
      </div>
      <span className="mt-5 inline-flex rounded-full bg-[var(--warn-soft)] px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wider text-[var(--warn)]">
        Pending review
      </span>
      <h1 className="mt-3 font-display text-[2rem] font-extrabold leading-[1.08] tracking-[-0.03em] sm:text-[2.35rem]">{title}</h1>

      {emailStep && (
        <div className="note-ok mt-5 rounded-2xl px-4 py-3 text-sm">
          <p>
            <span className="font-semibold">Step 1: check your email.</span> We sent a confirmation link to{" "}
            <span className="font-semibold">{email}</span>. An administrator can approve your account once you have clicked it.
          </p>
          <button
            type="button"
            className="mt-1 font-semibold underline disabled:opacity-60"
            disabled={resend.busy === "send"}
            onClick={() => void resend.run("send", () => resendVerification(email!), "A new link is on its way.")}
          >
            {resend.busy === "send" ? "Sending…" : "Didn't get it? Send it again"}
          </button>
          {resend.message && <p className="mt-1">{resend.message}</p>}
          {resend.error && <p className="note-danger mt-2 rounded-xl px-3 py-2">{resend.error}</p>}
        </div>
      )}

      <p className="mt-4 text-[15px] leading-relaxed text-[var(--auth-ink-soft)]">
        Your documents are under review. An administrator will approve or reject this application before the account
        can sign in.
      </p>

      <ol className="auth-surface mt-6 space-y-0 rounded-[1.35rem] p-5">
        {timeline.map(({ icon: Icon, label, state }, i) => (
          <li key={label} className="relative flex items-center gap-3 pb-5 last:pb-0">
            {i < timeline.length - 1 && (
              <span aria-hidden className={cn("absolute left-[0.95rem] top-8 h-[calc(100%-2rem)] w-px", state === "done" ? "bg-[var(--auth-green)]" : "bg-[var(--auth-line-strong)]")} />
            )}
            <span
              className={cn(
                "grid h-8 w-8 shrink-0 place-items-center rounded-full",
                state === "done" && "bg-[var(--auth-green)] text-white dark:text-[#04170b]",
                state === "current" && "bg-[color-mix(in_srgb,var(--auth-gold)_25%,transparent)] text-[#8a6a1c] ring-2 ring-[var(--auth-gold)] dark:text-[#e3c473]",
                state === "next" && "border border-[var(--auth-line-strong)] text-[var(--auth-ink-faint)]",
              )}
            >
              <Icon className="h-4 w-4" />
            </span>
            <span className={cn("text-sm", state === "next" ? "text-[var(--auth-ink-faint)]" : "font-semibold text-[var(--auth-ink)]")}>{label}</span>
          </li>
        ))}
      </ol>

      <p className="mt-4 text-sm text-[var(--auth-ink-soft)]">
        You will not be able to access a dashboard until verification is complete. Keep your campus ID handy for
        follow-up.
      </p>

      {showDemoLogins() && (
        <div className="mt-5 rounded-2xl border border-dashed border-[var(--auth-line-strong)] bg-[color-mix(in_srgb,var(--auth-ink)_3%,transparent)] p-4 text-sm">
          <p className="font-semibold text-[var(--auth-ink)]">Demo: approve it yourself</p>
          <ol className="mt-2 list-decimal space-y-1 pl-5 text-[var(--auth-ink-soft)]">
            <li>Open the admin workspace and click <span className="font-semibold text-[var(--auth-ink)]">Approve</span> on your application.</li>
            <li>Sign out, then log in with the email and password you just registered.</li>
          </ol>
          <button
            type="button"
            disabled={busy}
            onClick={() => void reviewAsAdmin()}
            className="mt-3 inline-flex h-10 items-center gap-1.5 rounded-xl bg-[var(--auth-navy)] px-4 text-[13px] font-semibold text-white transition-transform hover:-translate-y-0.5 disabled:opacity-60 dark:bg-[#1c2e4e]"
          >
            {busy ? "Opening…" : "Review as admin"} <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      )}
      <Link href={loginHref} className="auth-primary mt-6">
        <ArrowLeft className="h-[1.1rem] w-[1.1rem]" /> Back to login
      </Link>
    </div>
  );
}
