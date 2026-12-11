import { cn } from "@/lib/utils";
import type { HTMLAttributes } from "react";

/**
 * The base surface. `tone` picks the surface instead of overriding it with a
 * bg-* class, which would lose to the base class (cn does not merge conflicts).
 */
export function Card({
  className,
  tone = "default",
  ...props
}: HTMLAttributes<HTMLDivElement> & { tone?: "default" | "muted" | "navy" | "flat" }) {
  // cn() does not resolve conflicts, so a padding passed in replaces the default instead of fighting it.
  const ownPadding = /(^|\s)p-(\d|\[)/.test(className ?? "");
  return (
    <div
      className={cn(
        "rounded-2xl border",
        !ownPadding && "p-5",
        tone === "default" && "border-border bg-surface shadow-[var(--shadow)]",
        tone === "muted" && "border-border bg-surface-2",
        tone === "flat" && "border-border bg-surface",
        tone === "navy" && "border-transparent bg-navy text-on-navy dark:border-border",
        className,
      )}
      {...props}
    />
  );
}

/** A titled section inside a page: heading, optional description and actions. */
export function SectionHeader({
  title,
  description,
  action,
  className,
  as: Tag = "h2",
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
  as?: "h2" | "h3";
}) {
  return (
    <div className={cn("flex flex-wrap items-end justify-between gap-3", className)}>
      <div className="min-w-0">
        <Tag
          className={cn(
            "border-l-[3px] border-brand pl-3 font-extrabold leading-tight",
            Tag === "h2" ? "text-xl sm:text-[1.5rem]" : "text-base",
          )}
        >
          {title}
        </Tag>
        {description && <p className="mt-1.5 pl-[15px] text-sm text-muted">{description}</p>}
      </div>
      {action}
    </div>
  );
}
