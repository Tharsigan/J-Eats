import { roleByKey, type AuthRoleKey } from "@/components/auth/roles";
import { cn } from "@/lib/utils";
import { ArrowLeft, ArrowRight, Check, CircleAlert, LoaderCircle } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

const STEPS = ["Choose role", "Your details", "Verification"];

/** Three-step progress for registration: role, details and documents, admin review. */
export function RegisterSteps({ step }: { step: 1 | 2 | 3 }) {
  return (
    <ol aria-label="Registration progress" className="auth-enter mb-8 flex items-center gap-2">
      {STEPS.map((label, i) => {
        const n = i + 1;
        const done = n < step;
        const current = n === step;
        return (
          <li key={label} aria-current={current ? "step" : undefined} className="flex flex-1 items-center gap-2 last:flex-none">
            <span
              className={cn(
                "grid h-7 w-7 shrink-0 place-items-center rounded-full text-xs font-bold transition-colors duration-300",
                done && "bg-[var(--auth-green)] text-white dark:text-[#04170b]",
                current && "bg-[var(--auth-navy)] text-white ring-4 ring-[color-mix(in_srgb,var(--auth-navy)_12%,transparent)] dark:bg-[var(--auth-gold)] dark:text-[#0c1d37] dark:ring-[color-mix(in_srgb,var(--auth-gold)_18%,transparent)]",
                !done && !current && "border border-[var(--auth-line-strong)] text-[var(--auth-ink-faint)]",
              )}
            >
              {done ? <Check className="h-3.5 w-3.5" strokeWidth={3} /> : n}
            </span>
            <span
              className={cn(
                "hidden whitespace-nowrap text-xs font-semibold min-[400px]:inline",
                current ? "text-[var(--auth-ink)]" : "text-[var(--auth-ink-faint)]",
              )}
            >
              {label}
            </span>
            {n < STEPS.length && (
              <span className="h-px min-w-3 flex-1 overflow-hidden rounded-full bg-[var(--auth-line-strong)]">
                <span className={cn("block h-full bg-[var(--auth-green)] transition-[width] duration-500", done ? "w-full" : "w-0")} />
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** Heading block for a role's registration form, with a way back to the role choice. */
export function RegisterHeader({ role, title, subtitle }: { role: AuthRoleKey; title: string; subtitle: string }) {
  const info = roleByKey(role);
  const Icon = info.icon;
  return (
    <div className="auth-enter" data-tone={role}>
      <div className="flex items-center justify-between gap-3">
        <span className="inline-flex items-center gap-2.5">
          <span className="role-medallion !h-9 !w-9 !rounded-xl">
            <Icon className="h-[1.1rem] w-[1.1rem]" />
          </span>
          <span className="text-[11px] font-semibold uppercase tracking-[0.18em] text-[var(--tone)]">{info.tagline}</span>
        </span>
        <Link
          href="/register"
          className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-[var(--auth-ink-soft)] transition-colors hover:bg-[color-mix(in_srgb,var(--auth-ink)_6%,transparent)] hover:text-[var(--auth-ink)]"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Change role
        </Link>
      </div>
      <h1 className="mt-3 font-display text-[2rem] font-extrabold leading-[1.08] tracking-[-0.03em] sm:text-[2.35rem]">{title}</h1>
      <p className="mt-2.5 text-[15px] leading-relaxed text-[var(--auth-ink-soft)]">{subtitle}</p>
    </div>
  );
}

/** A titled group of fields inside a registration form. */
export function FormSection({
  index,
  title,
  description,
  children,
  className,
}: {
  index: number;
  title: string;
  description?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <fieldset className={cn("auth-enter rounded-[1.35rem] p-5 auth-surface sm:p-6", `auth-enter-${Math.min(index, 4)}`, className)}>
      <legend className="sr-only">{title}</legend>
      <div className="mb-5 flex items-start gap-3">
        <span className="grid h-6 w-6 shrink-0 place-items-center rounded-md bg-[color-mix(in_srgb,var(--auth-gold)_28%,transparent)] text-[11px] font-bold text-[#7a5d18] dark:text-[#e3c473]">
          {index}
        </span>
        <div>
          <p className="font-display text-[15px] font-bold leading-tight text-[var(--auth-ink)]">{title}</p>
          {description && <p className="mt-0.5 text-xs text-[var(--auth-ink-faint)]">{description}</p>}
        </div>
      </div>
      <div className="space-y-5">{children}</div>
    </fieldset>
  );
}

/** The summary of field problems and any error from the server. */
export function FormAlerts({ summary, error }: { summary?: string; error?: string }) {
  return (
    <>
      {summary && (
        <p role="alert" className="note-danger auth-enter flex items-start gap-2 rounded-xl px-3.5 py-3 text-sm">
          <CircleAlert aria-hidden className="mt-0.5 h-4 w-4 shrink-0" />
          {summary}
        </p>
      )}
      {error && (
        <p role="alert" className="note-danger auth-enter flex items-start gap-2 rounded-xl px-3.5 py-3 text-sm">
          <CircleAlert aria-hidden className="mt-0.5 h-4 w-4 shrink-0" />
          {error}
        </p>
      )}
    </>
  );
}

export function SubmitButton({ busy }: { busy: boolean }) {
  return (
    <button type="submit" className="auth-primary" disabled={busy}>
      {busy ? (
        <>
          <LoaderCircle aria-hidden className="auth-spin h-[1.1rem] w-[1.1rem]" />
          Submitting…
        </>
      ) : (
        <>
          Submit for verification
          <ArrowRight aria-hidden className="h-[1.1rem] w-[1.1rem]" />
        </>
      )}
    </button>
  );
}

/** Footnote under each registration form. */
export function RegisterFootnote({ loginHref }: { loginHref: string }) {
  return (
    <p className="text-center text-xs leading-relaxed text-[var(--auth-ink-faint)]">
      An administrator reviews your documents before the account is activated. Already registered?{" "}
      <Link href={loginHref} className="font-semibold text-[var(--auth-green)] hover:underline">
        Log in
      </Link>
    </p>
  );
}
