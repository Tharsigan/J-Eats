import { FieldError } from "@/components/auth/FieldError";
import type { InputHTMLAttributes, ReactNode } from "react";

/** A labelled text input that shows its own error message and marks itself invalid. */
export function TextField({
  id,
  label,
  hint,
  error,
  value,
  onValueChange,
  ...input
}: {
  id: string;
  label: ReactNode;
  hint?: ReactNode;
  error?: string;
  value: string;
  onValueChange: (value: string) => void;
} & Omit<InputHTMLAttributes<HTMLInputElement>, "id" | "value" | "onChange">) {
  const errorId = `${id}-error`;
  return (
    <label htmlFor={id} className="block text-sm font-semibold">
      {label}
      {hint && <span className="mt-0.5 block text-xs font-normal text-muted">{hint}</span>}
      <input
        {...input}
        id={id}
        className="field mt-1"
        value={value}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : undefined}
        onChange={(e) => onValueChange(e.target.value)}
      />
      <FieldError id={errorId} message={error} />
    </label>
  );
}
