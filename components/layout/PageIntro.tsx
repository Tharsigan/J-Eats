"use client";

import { anyLive } from "@/lib/api/client";
import { NAV } from "@/lib/nav";
import type { Role } from "@/lib/types";
import { ChevronRight, type LucideIcon } from "lucide-react";
import { usePathname } from "next/navigation";
import { createElement } from "react";

const ROLE_BY_PREFIX: Record<string, Role> = { customer: "customer", courier: "courier", cafeteria: "cafeteria", admin: "admin" };

/** The nav icon for the current page, so each header carries the same mark as its menu entry. */
function useNavIcon(): LucideIcon | undefined {
  const pathname = usePathname() ?? "";
  const role = ROLE_BY_PREFIX[pathname.split("/")[1] ?? ""];
  if (!role) return undefined;
  const items = NAV[role];
  const exact = items.find((i) => i.href === pathname);
  if (exact) return exact.icon;
  return [...items]
    .filter((i) => i.href !== `/${role}` && i.href !== "/" && pathname.startsWith(`${i.href}/`))
    .sort((a, b) => b.href.length - a.href.length)[0]?.icon;
}

/**
 * Page header used by every workspace page: the page's icon, breadcrumb, title,
 * one line of context and an optional set of actions on the right.
 */
export function PageIntro({
  crumb,
  title,
  subtitle,
  actions,
  icon,
}: {
  crumb?: string;
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  icon?: LucideIcon;
}) {
  const navIcon = useNavIcon();
  const Icon = icon ?? navIcon;
  const parts = crumb ? crumb.split("/").map((p) => p.trim()).filter(Boolean) : [];
  return (
    <header className="mb-7 flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
      <div className="flex min-w-0 items-start gap-4">
        {Icon && (
          <span className="mt-1 hidden h-12 w-12 shrink-0 place-items-center rounded-2xl bg-[var(--role-soft,var(--brand-soft))] text-[var(--role,var(--brand))] shadow-[0_0_0_1px_color-mix(in_srgb,var(--role,var(--brand))_14%,transparent)_inset] sm:grid">
            {createElement(Icon, { "aria-hidden": true, className: "h-[22px] w-[22px]" })}
          </span>
        )}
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
          <h1 className="mt-1 text-[1.75rem] font-extrabold leading-[1.1] tracking-[-0.025em] text-navy sm:text-[2.125rem] dark:text-text">{title}</h1>
          {subtitle && <p className="mt-2 max-w-2xl text-[0.9375rem] leading-relaxed text-muted">{subtitle}</p>}
          {!anyLive() && (
            <p className="mt-3 inline-flex items-center gap-1.5 rounded-full border border-border bg-surface px-2.5 py-0.5 text-[11px] font-medium text-muted">
              <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-warn" />
              Demo data · integrations not connected
            </p>
          )}
        </div>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
