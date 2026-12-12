import { anyLive } from "@/lib/api/client";
import { ChevronRight } from "lucide-react";

/**
 * Page header used by every workspace page: breadcrumb, title, one line of context
 * and an optional set of actions on the right.
 */
export function PageIntro({
  crumb,
  title,
  subtitle,
  actions,
}: {
  crumb?: string;
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}) {
  const parts = crumb ? crumb.split("/").map((p) => p.trim()).filter(Boolean) : [];
  return (
    <header className="mb-7 flex flex-wrap items-end justify-between gap-4 border-b border-border pb-5">
      <div className="min-w-0">
        {parts.length > 0 && (
          <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1 text-xs font-medium text-muted">
            {parts.map((p, i) => (
              <span key={`${p}-${i}`} className="inline-flex items-center gap-1">
                {i > 0 && <ChevronRight aria-hidden className="h-3 w-3 text-subtle" />}
                <span className={i === parts.length - 1 ? "text-text" : undefined}>{p}</span>
              </span>
            ))}
          </nav>
        )}
        <h1 className="mt-1.5 text-[1.75rem] font-extrabold text-navy sm:text-[2rem] dark:text-text">{title}</h1>
        {subtitle && <p className="mt-1.5 max-w-2xl text-sm text-muted">{subtitle}</p>}
        {!anyLive() && (
          <p className="mt-2.5 inline-flex items-center gap-1.5 rounded-md bg-surface-2 px-2 py-0.5 text-[11px] font-medium text-muted">
            <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-warn" />
            Demo data · integrations not connected
          </p>
        )}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
