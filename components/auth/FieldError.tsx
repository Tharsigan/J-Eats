import { CircleAlert } from "lucide-react";

/** A short message under a form field, read out by screen readers via aria-describedby. */
export function FieldError({ id, message }: { id: string; message?: string }) {
  if (!message) return null;
  return (
    <p id={id} role="alert" className="field-error auth-enter mt-1.5 flex items-start gap-1.5 text-xs font-medium">
      <CircleAlert aria-hidden className="mt-px h-3.5 w-3.5 shrink-0" />
      {message}
    </p>
  );
}
