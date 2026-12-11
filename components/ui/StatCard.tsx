import { cn } from "@/lib/utils";
import { ArrowUpRight } from "lucide-react";
import Link from "next/link";

export function StatCard({
  label,
  value,
  hint,
  href,
  tone = "default",
}: {
  label: string;
  value: string;
  hint?: string;
  /** Makes the whole card a link to the page with the details. */
  href?: string;
  /** Emphasise one figure on a page (for example money owed) without inventing a new card. */
  tone?: "default" | "brand" | "warn";
}) {
  const body = (
    <div
      className={cn(
        "relative h-full rounded-2xl border border-border bg-surface p-4 shadow-[var(--shadow)] sm:p-5",
        "before:absolute before:inset-y-4 before:left-0 before:w-[3px] before:rounded-r-full",
        tone === "default" && "before:bg-transparent",
        tone === "brand" && "before:bg-brand",
        tone === "warn" && "before:bg-warn",
        href && "transition-[border-color,box-shadow] duration-150 group-hover:border-border-strong group-hover:shadow-[var(--shadow-raised)]",
      )}
    >
      <p className="flex items-center justify-between gap-2 text-[13px] font-medium text-muted">
        {label}
        {href && <ArrowUpRight aria-hidden className="h-3.5 w-3.5 opacity-0 transition-opacity group-hover:opacity-100" />}
      </p>
      <p className="num mt-2 font-display text-[1.75rem] font-bold leading-none tracking-tight">{value}</p>
      {hint && <p className="mt-2.5 text-xs leading-relaxed text-muted">{hint}</p>}
    </div>
  );
  return href ? (
    <Link href={href} className="group block h-full rounded-2xl" aria-label={`${label}: ${value}`}>
      {body}
    </Link>
  ) : (
    body
  );
}
