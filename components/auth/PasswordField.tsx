"use client";

import { TextField } from "@/components/auth/TextField";
import { MIN_PASSWORD } from "@/lib/validation/registration";
import { cn } from "@/lib/utils";
import { Eye, EyeOff, Lock } from "lucide-react";
import { useState, type InputHTMLAttributes, type ReactNode } from "react";

/** Show / hide control for a password input. */
export function RevealButton({ shown, onToggle }: { shown: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-label={shown ? "Hide password" : "Show password"}
      aria-pressed={shown}
      className="grid h-10 w-10 place-items-center rounded-xl text-[var(--auth-ink-faint)] transition-colors hover:bg-[color-mix(in_srgb,var(--auth-ink)_6%,transparent)] hover:text-[var(--auth-ink)]"
    >
      {shown ? <EyeOff className="h-[1.1rem] w-[1.1rem]" /> : <Eye className="h-[1.1rem] w-[1.1rem]" />}
    </button>
  );
}

/**
 * A rough guide to password strength, shown under new passwords. It only advises: the
 * rule the form and the API enforce is still the MIN_PASSWORD length.
 */
export function passwordStrength(value: string): { score: 0 | 1 | 2 | 3 | 4; label: string } {
  if (!value) return { score: 0, label: "" };
  if (value.length < MIN_PASSWORD) return { score: 1, label: "Too short" };
  let points = 0;
  if (value.length >= 10) points++;
  if (/[a-z]/.test(value) && /[A-Z]/.test(value)) points++;
  if (/\d/.test(value)) points++;
  if (/[^A-Za-z0-9]/.test(value)) points++;
  if (points <= 1) return { score: 2, label: "Fair" };
  if (points <= 2) return { score: 3, label: "Good" };
  return { score: 4, label: "Strong" };
}

const BAR = ["", "bg-[var(--danger)]", "bg-[#d59a2a]", "bg-[#5aa86f]", "bg-[var(--auth-green)]"];

export function PasswordField({
  id,
  label = "Password",
  value,
  onValueChange,
  error,
  hint,
  meter = false,
  ...input
}: {
  id: string;
  label?: ReactNode;
  value: string;
  onValueChange: (value: string) => void;
  error?: string;
  hint?: ReactNode;
  /** Show the strength meter (new passwords only). */
  meter?: boolean;
} & Omit<InputHTMLAttributes<HTMLInputElement>, "id" | "value" | "onChange" | "type">) {
  const [shown, setShown] = useState(false);
  const strength = passwordStrength(value);
  return (
    <div>
      <TextField
        {...input}
        id={id}
        label={label}
        hint={hint}
        icon={Lock}
        type={shown ? "text" : "password"}
        value={value}
        error={error}
        onValueChange={onValueChange}
        trailing={<RevealButton shown={shown} onToggle={() => setShown((v) => !v)} />}
      />
      {meter && value && (
        <div className="auth-enter mt-2 flex items-center gap-3" aria-live="polite">
          <div className="grid flex-1 grid-cols-4 gap-1.5" aria-hidden>
            {[1, 2, 3, 4].map((n) => (
              <span
                key={n}
                className={cn(
                  "h-1.5 rounded-full transition-colors duration-300",
                  n <= strength.score ? BAR[strength.score] : "bg-[color-mix(in_srgb,var(--auth-ink)_10%,transparent)]",
                )}
              />
            ))}
          </div>
          <span className="w-16 text-right text-xs font-semibold text-[var(--auth-ink-soft)]">{strength.label}</span>
        </div>
      )}
    </div>
  );
}
