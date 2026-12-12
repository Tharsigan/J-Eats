import { FieldError } from "@/components/auth/FieldError";
import { ChevronDown, type LucideIcon } from "lucide-react";
import type { ReactNode, SelectHTMLAttributes } from "react";

/** A native select dressed to match the auth inputs: keyboard and screen-reader friendly. */
export function SelectField({
  id,
  label,
  hint,
  error,
  icon: Icon,
  children,
  ...select
}: {
  id: string;
  label: ReactNode;
  hint?: ReactNode;
  error?: string;
  icon?: LucideIcon;
  children: ReactNode;
} & Omit<SelectHTMLAttributes<HTMLSelectElement>, "id">) {
  const errorId = `${id}-error`;
  return (
    <div>
      <label htmlFor={id} className="auth-label">
        {label}
      </label>
      {hint && <span className="mt-0.5 block text-xs text-[var(--auth-ink-faint)]">{hint}</span>}
      <div className="auth-field-wrap relative mt-1.5">
        {Icon && <Icon aria-hidden className="auth-field-icon" />}
        <select
          {...select}
          id={id}
          className="auth-input"
          data-icon={Icon ? "true" : undefined}
          data-valid={select.value && !error ? "true" : undefined}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : undefined}
        >
          {children}
        </select>
        <ChevronDown aria-hidden className="pointer-events-none absolute right-4 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--auth-ink-faint)]" />
      </div>
      <FieldError id={errorId} message={error} />
    </div>
  );
}
