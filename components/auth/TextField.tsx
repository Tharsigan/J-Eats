import { FieldError } from "@/components/auth/FieldError";
import { CircleCheck, type LucideIcon } from "lucide-react";
import type { InputHTMLAttributes, ReactNode } from "react";

/** A labelled text input that shows its own error message and marks itself invalid. */
export function TextField({
  id,
  label,
  hint,
  error,
  value,
  onValueChange,
  icon: Icon,
  valid,
  trailing,
  ...input
}: {
  id: string;
  label: ReactNode;
  hint?: ReactNode;
  error?: string;
  value: string;
  onValueChange: (value: string) => void;
  /** Leading icon inside the input. */
  icon?: LucideIcon;
  /** Shows a quiet green check once the value passes the form's own check. */
  valid?: boolean;
  /** Replaces the check slot, e.g. a show-password button. */
  trailing?: ReactNode;
} & Omit<InputHTMLAttributes<HTMLInputElement>, "id" | "value" | "onChange">) {
  const errorId = `${id}-error`;
  const hintId = `${id}-hint`;
  const showValid = Boolean(valid) && !error && !trailing;
  return (
    <div>
      <label htmlFor={id} className="auth-label">
        {label}
      </label>
      {hint && (
        <span id={hintId} className="mt-0.5 block text-xs text-[var(--auth-ink-faint)]">
          {hint}
        </span>
      )}
      <div className="auth-field-wrap relative mt-1.5">
        {Icon && <Icon aria-hidden className="auth-field-icon" />}
        <input
          {...input}
          id={id}
          className="auth-input"
          data-icon={Icon ? "true" : undefined}
          data-trailing={showValid || trailing ? "true" : undefined}
          data-valid={showValid ? "true" : undefined}
          value={value}
          aria-invalid={error ? true : undefined}
          aria-describedby={[error ? errorId : "", hint ? hintId : ""].filter(Boolean).join(" ") || undefined}
          onChange={(e) => onValueChange(e.target.value)}
        />
        {showValid && (
          <CircleCheck aria-hidden className="auth-enter absolute right-4 top-1/2 h-[1.1rem] w-[1.1rem] -translate-y-1/2 text-[var(--auth-green)]" />
        )}
        {trailing && <span className="absolute inset-y-0 right-1.5 flex items-center">{trailing}</span>}
      </div>
      <FieldError id={errorId} message={error} />
    </div>
  );
}
