import Link from "next/link";
import { Card } from "./Card";

export function StatCard({
  label,
  value,
  hint,
  href,
}: {
  label: string;
  value: string;
  hint?: string;
  /** Makes the whole card a link to the page with the details. */
  href?: string;
}) {
  const body = (
    <Card className={href ? "h-full transition hover:border-brand/50 hover:shadow-md" : undefined}>
      <p className="text-sm text-muted">{label}</p>
      <p className="mt-2 text-3xl font-bold tracking-tight">{value}</p>
      {hint && <p className="mt-2 text-xs text-muted">{hint}</p>}
    </Card>
  );
  return href ? (
    <Link href={href} className="block rounded-[1.4rem] focus-visible:outline-2 focus-visible:outline-brand" aria-label={`${label}: ${value}`}>
      {body}
    </Link>
  ) : (
    body
  );
}
