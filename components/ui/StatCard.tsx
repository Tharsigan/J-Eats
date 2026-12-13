import { cn } from "@/lib/utils";
import { ArrowUpRight, type LucideIcon } from "lucide-react";
import Link from "next/link";

type Tone = "default" | "brand" | "warn" | "danger" | "info" | "navy";

const ICON_TONE: Record<Tone, string> = {
  default: "bg-surface-2 text-muted",
  brand: "bg-brand-soft text-brand",
  warn: "bg-warn-soft text-warn",
  danger: "bg-danger-soft text-danger",
  info: "bg-blue-soft text-blue",
  navy: "bg-white/10 text-[#8fe3a8]",
};

export function StatCard({
  label,
  value,
  hint,
  href,
  tone = "default",
  icon: Icon,
}: {
  label: string;
  value: string;
  hint?: string;
  /** Makes the whole card a link to the page with the details. */
  href?: string;
  /** Emphasise one figure on a page (for example money owed) without inventing a new card. */
  tone?: Tone;
  icon?: LucideIcon;
}) {
  const navy = tone === "navy";
  const body = (
    <div
      className={cn(
        "relative flex h-full flex-col rounded-2xl border p-4 sm:p-5",
        navy ? "border-transparent bg-navy text-on-navy dark:border-border" : "border-border bg-surface shadow-[var(--shadow)]",
        href && "transition-[border-color,box-shadow,transform] duration-200 group-hover:-translate-y-0.5 group-hover:border-border-strong group-hover:shadow-[var(--shadow-raised)]",
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <p className={cn("text-[13px] font-medium", navy ? "text-white/70" : "text-muted")}>{label}</p>
        {Icon ? (
          <span className={cn("grid h-8 w-8 shrink-0 place-items-center rounded-lg", ICON_TONE[tone])}>
            <Icon aria-hidden className="h-4 w-4" />
          </span>
        ) : (
          href && <ArrowUpRight aria-hidden className="h-3.5 w-3.5 text-subtle opacity-0 transition-opacity group-hover:opacity-100" />
        )}
      </div>
      <p
        className={cn(
          "num mt-2 font-display text-[1.75rem] font-extrabold leading-none tracking-[-0.02em]",
          navy ? "text-white" : tone === "danger" ? "text-danger" : "text-navy dark:text-text",
        )}
      >
        {value}
      </p>
      {hint && <p className={cn("mt-auto pt-3 text-xs leading-relaxed", navy ? "text-white/65" : "text-muted")}>{hint}</p>}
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
