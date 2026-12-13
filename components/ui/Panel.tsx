import { cn } from "@/lib/utils";
import type { LucideIcon } from "lucide-react";

/**
 * The workspace card: an optional header (icon, title, description, actions) over a body.
 * `flush` drops the body padding so a table or list can run edge to edge.
 */
export function Panel({
  title,
  description,
  icon: Icon,
  actions,
  flush = false,
  className,
  bodyClassName,
  children,
  id,
}: {
  title?: React.ReactNode;
  description?: React.ReactNode;
  icon?: LucideIcon;
  actions?: React.ReactNode;
  flush?: boolean;
  className?: string;
  bodyClassName?: string;
  children?: React.ReactNode;
  id?: string;
}) {
  return (
    <section id={id} className={cn("panel min-w-0", className)}>
      {(title || actions) && (
        <header className="panel-head">
          <div className="flex min-w-0 items-start gap-3">
            {Icon && (
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-[var(--role-soft,var(--brand-soft))] text-[var(--role,var(--brand))]">
                <Icon aria-hidden className="h-[18px] w-[18px]" />
              </span>
            )}
            <div className="min-w-0">
              {title && <h2 className="font-display text-[1.0625rem] font-bold leading-snug">{title}</h2>}
              {description && <p className="mt-0.5 text-[13px] leading-relaxed text-muted">{description}</p>}
            </div>
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={cn(flush ? "overflow-x-auto" : "panel-body", bodyClassName)}>{children}</div>
    </section>
  );
}

/** A labelled figure inside a panel: label on the left, value on the right. */
export function KeyRow({ label, value, strong, tone }: { label: React.ReactNode; value: React.ReactNode; strong?: boolean; tone?: "danger" | "brand" | "warn" }) {
  return (
    <div className={cn("flex items-baseline justify-between gap-4 py-2 text-sm", strong && "border-t border-border pt-3 font-semibold")}>
      <dt className={cn(strong ? "text-text" : "text-muted")}>{label}</dt>
      <dd className={cn("num text-right", tone === "danger" && "text-danger", tone === "brand" && "text-brand", tone === "warn" && "text-warn")}>{value}</dd>
    </div>
  );
}

/** What a list or table shows when it has nothing in it. */
export function EmptyState({
  icon: Icon,
  title,
  children,
  action,
  className,
}: {
  icon?: LucideIcon;
  title: React.ReactNode;
  children?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center px-6 py-10 text-center", className)}>
      {Icon && (
        <span className="grid h-12 w-12 place-items-center rounded-2xl bg-surface-2 text-subtle">
          <Icon aria-hidden className="h-6 w-6" />
        </span>
      )}
      <p className="mt-3 font-display text-[15px] font-bold">{title}</p>
      {children && <div className="mt-1 max-w-sm text-sm text-muted">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** Rounded pill tabs. Pass `value`/`onChange` for in-page filters. */
export function PillTabs<T extends string>({
  value,
  onChange,
  options,
  label,
  className,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: React.ReactNode; count?: number; icon?: LucideIcon }[];
  label: string;
  className?: string;
}) {
  return (
    <div role="tablist" aria-label={label} className={cn("pill-tabs", className)}>
      {options.map((o) => {
        const Icon = o.icon;
        return (
          <button key={o.value} type="button" role="tab" aria-selected={value === o.value} className="pill-tab" onClick={() => onChange(o.value)}>
            {Icon && <Icon aria-hidden className="h-3.5 w-3.5" />}
            {o.label}
            {o.count !== undefined && <span className="pill-count num">{o.count}</span>}
          </button>
        );
      })}
    </div>
  );
}

/** Shown where a feature reads the real money ledger and the browser demo has none. */
export function ApiRequired({ children }: { children: React.ReactNode }) {
  return (
    <div className="panel flex items-start gap-4 p-5">
      <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-blue-soft text-blue">
        <svg aria-hidden viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <ellipse cx="12" cy="5" rx="9" ry="3" />
          <path d="M3 5v14a9 3 0 0 0 18 0V5" />
          <path d="M3 12a9 3 0 0 0 18 0" />
        </svg>
      </span>
      <div className="min-w-0">
        <p className="font-display font-bold">Connect the J Eats API to see this</p>
        <p className="mt-1 text-sm text-muted">{children}</p>
      </div>
    </div>
  );
}
