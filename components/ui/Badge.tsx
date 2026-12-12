import { cn } from "@/lib/utils";

export type BadgeTone = "brand" | "soft" | "warn" | "danger" | "muted" | "info" | "navy";

export function Badge({
  children,
  className,
  tone = "brand",
  dot = false,
}: {
  children: React.ReactNode;
  className?: string;
  tone?: BadgeTone;
  /** A small leading dot, for live statuses. */
  dot?: boolean;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold leading-5",
        tone === "brand" && "bg-brand text-on-brand",
        tone === "soft" && "bg-brand-soft text-brand",
        tone === "warn" && "bg-warn-soft text-warn",
        tone === "danger" && "bg-danger-soft text-danger",
        tone === "muted" && "bg-surface-2 text-muted",
        tone === "info" && "bg-blue-soft text-blue",
        tone === "navy" && "bg-navy text-on-navy",
        className,
      )}
    >
      {dot && <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}
