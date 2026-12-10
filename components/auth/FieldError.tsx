/** A short message under a form field, read out by screen readers via aria-describedby. */
export function FieldError({ id, message }: { id: string; message?: string }) {
  if (!message) return null;
  return (
    <p id={id} role="alert" className="field-error mt-1 text-xs font-semibold">
      {message}
    </p>
  );
}
