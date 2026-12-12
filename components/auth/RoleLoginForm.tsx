"use client";

import { AuthHeading } from "@/components/auth/AuthHeading";
import { RevealButton } from "@/components/auth/PasswordField";
import { roleByKey, type AuthRoleKey } from "@/components/auth/roles";
import { ArrowRight, CircleAlert, Lock, LoaderCircle, UserRound } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent, type ReactNode } from "react";

export function RoleLoginForm({
  role,
  title,
  subtitle,
  identifierLabel,
  identifierPlaceholder,
  identifier,
  onIdentifierChange,
  password,
  onPasswordChange,
  error,
  busy,
  onSubmit,
  children,
  footer,
  extraNote,
}: {
  /** Which role this form signs in: sets the icon and colour. */
  role: AuthRoleKey;
  title: string;
  subtitle: string;
  identifierLabel: string;
  identifierPlaceholder: string;
  identifier: string;
  onIdentifierChange: (value: string) => void;
  password: string;
  onPasswordChange: (value: string) => void;
  error: string;
  busy: boolean;
  onSubmit: () => void;
  children?: ReactNode;
  footer?: ReactNode;
  extraNote?: ReactNode;
}) {
  const [show, setShow] = useState(false);
  const info = roleByKey(role);
  const Icon = info.icon;

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    onSubmit();
  }

  return (
    <div data-tone={role}>
      <AuthHeading
        tone={role}
        icon={<Icon className="h-[1.1rem] w-[1.1rem]" />}
        eyebrow={`${info.title} · ${info.tagline}`}
        title={title}
        subtitle={subtitle}
      />
      <form className="auth-enter auth-enter-1 mt-7 space-y-5" onSubmit={handleSubmit}>
        {children}
        <div>
          <label htmlFor="login-identifier" className="auth-label">
            {identifierLabel}
          </label>
          <div className="auth-field-wrap relative mt-1.5">
            <UserRound aria-hidden className="auth-field-icon" />
            <input
              id="login-identifier"
              className="auth-input"
              data-icon="true"
              autoComplete="username"
              value={identifier}
              placeholder={identifierPlaceholder}
              onChange={(e) => onIdentifierChange(e.target.value)}
            />
          </div>
        </div>
        <div>
          <div className="flex items-baseline justify-between gap-3">
            <label htmlFor="login-password" className="auth-label">
              Password
            </label>
            <Link href="/forgot-password" className="text-xs font-semibold text-[var(--auth-green)] hover:underline">
              Forgot password?
            </Link>
          </div>
          <div className="auth-field-wrap relative mt-1.5">
            <Lock aria-hidden className="auth-field-icon" />
            <input
              id="login-password"
              className="auth-input"
              data-icon="true"
              data-trailing="true"
              autoComplete="current-password"
              aria-invalid={error ? true : undefined}
              type={show ? "text" : "password"}
              value={password}
              onChange={(e) => onPasswordChange(e.target.value)}
            />
            <span className="absolute inset-y-0 right-1.5 flex items-center">
              <RevealButton shown={show} onToggle={() => setShow((v) => !v)} />
            </span>
          </div>
        </div>
        {extraNote && <div className="text-xs leading-relaxed text-[var(--auth-ink-soft)]">{extraNote}</div>}
        {error && (
          <p role="alert" className="note-danger auth-enter flex items-start gap-2 rounded-xl px-3.5 py-3 text-sm">
            <CircleAlert aria-hidden className="mt-0.5 h-4 w-4 shrink-0" />
            {error}
          </p>
        )}
        <button type="submit" className="auth-primary" disabled={busy}>
          {busy ? (
            <>
              <LoaderCircle aria-hidden className="auth-spin h-[1.1rem] w-[1.1rem]" />
              Logging in…
            </>
          ) : (
            <>
              Log in
              <ArrowRight aria-hidden className="h-[1.1rem] w-[1.1rem]" />
            </>
          )}
        </button>
      </form>
      {footer && <div className="auth-enter auth-enter-2">{footer}</div>}
    </div>
  );
}

/** "New here?" line under a sign-in form. */
export function LoginFooterLink({ prompt, href, label }: { prompt: string; href: string; label: string }) {
  return (
    <p className="mt-6 text-center text-sm text-[var(--auth-ink-soft)]">
      {prompt}{" "}
      <Link href={href} className="font-semibold text-[var(--auth-green)] hover:underline">
        {label}
      </Link>
    </p>
  );
}

/** Seeded demo credentials, shown only in demo builds. */
export function DemoNote({ children }: { children: ReactNode }) {
  return (
    <div className="mt-4 rounded-2xl border border-dashed border-[var(--auth-line-strong)] bg-[color-mix(in_srgb,var(--auth-ink)_3%,transparent)] px-4 py-3 text-xs leading-relaxed text-[var(--auth-ink-soft)]">
      <span className="mr-1.5 rounded-md bg-[var(--auth-gold)]/25 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#8a6a1c] dark:text-[#e3c473]">
        Demo
      </span>
      {children}
    </div>
  );
}
