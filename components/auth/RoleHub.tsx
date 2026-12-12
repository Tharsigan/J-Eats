import { Badge } from "@/components/ui/Badge";
import { Card } from "@/components/ui/Card";
import { ArrowRight, type LucideIcon } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

export type RoleHubItem = {
  href: string;
  title: string;
  description: string;
  icon: LucideIcon;
  cta: string;
  badge?: string;
};

export function RoleHub({
  title,
  subtitle,
  items,
  footer,
}: {
  title: string;
  subtitle: string;
  items: RoleHubItem[];
  footer?: ReactNode;
}) {
  return (
    <Card className="p-6 sm:p-8">
      <h1 className="text-[1.75rem] font-bold sm:text-3xl">{title}</h1>
      <p className="mt-2 text-sm text-muted">{subtitle}</p>
      <ul className="mt-6 grid gap-3 sm:grid-cols-2">
        {items.map((item) => {
          const Icon = item.icon;
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                aria-label={item.cta}
                className="group flex h-full flex-col rounded-xl border border-border bg-bg-elevated p-4 transition-[border-color,box-shadow,background-color] duration-150 hover:border-brand/50 hover:bg-surface hover:shadow-[var(--shadow)]"
              >
                <div className="flex items-start justify-between gap-3">
                  <span className="grid h-10 w-10 place-items-center rounded-lg bg-brand-soft text-brand">
                    <Icon className="h-5 w-5" />
                  </span>
                  {item.badge ? <Badge tone="warn">{item.badge}</Badge> : null}
                </div>
                <h2 className="mt-3 text-base font-bold">{item.title}</h2>
                <p className="mt-1 flex-1 text-sm text-muted">{item.description}</p>
                <span className="mt-4 inline-flex items-center gap-1.5 text-sm font-semibold text-brand">
                  {item.cta}
                  <ArrowRight className="h-4 w-4 transition-transform duration-150 group-hover:translate-x-0.5" />
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
      {footer}
    </Card>
  );
}
