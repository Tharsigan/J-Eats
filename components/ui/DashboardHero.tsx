"use client";

import { anyLive } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import type { LucideIcon } from "lucide-react";

export type HeroStat = { label: string; value: React.ReactNode; hint?: React.ReactNode; icon?: LucideIcon };

/**
 * The navy welcome band at the top of each workspace dashboard. It carries the
 * greeting, the one or two controls that matter most right now, and the headline figures.
 */
export function DashboardHero({
  eyebrow,
  title,
  subtitle,
  actions,
  stats,
  children,
  className,
}: {
  eyebrow?: React.ReactNode;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  stats?: HeroStat[];
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("ws-hero mb-6 p-5 sm:p-7", className)}>
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-4">
        <div className="min-w-0 max-w-2xl">
          {eyebrow && (
            <p className="flex items-center gap-2.5 text-[11px] font-bold uppercase tracking-[0.16em] text-[#8fe3a8]">
              <span aria-hidden className="h-px w-5 bg-[#8fe3a8]" />
              {eyebrow}
            </p>
          )}
          <h1 className="mt-2.5 text-[1.875rem] font-extrabold leading-[1.08] tracking-[-0.03em] sm:text-[2.375rem]">{title}</h1>
          {subtitle && <p className="mt-2 text-[0.9375rem] leading-relaxed text-white/75">{subtitle}</p>}
          {!anyLive() && (
            <p className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] font-medium text-white/75">
              <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-[#f2b84b]" />
              Demo data · integrations not connected
            </p>
          )}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {stats && stats.length > 0 && (
        <dl className={cn("mt-6 grid gap-3", stats.length >= 4 ? "grid-cols-2 lg:grid-cols-4" : stats.length === 3 ? "grid-cols-1 sm:grid-cols-3" : "grid-cols-2")}>
          {stats.map((s) => {
            const Icon = s.icon;
            return (
              <div key={s.label} className="hero-stat p-4">
                <dt className="flex items-center gap-2 text-xs font-medium text-white/65">
                  {Icon && <Icon aria-hidden className="h-3.5 w-3.5 text-[#8fe3a8]" />}
                  {s.label}
                </dt>
                <dd className="num mt-1.5 font-display text-2xl font-extrabold tracking-[-0.02em] text-white sm:text-[1.75rem]">{s.value}</dd>
                {s.hint && <dd className="mt-1 text-xs text-white/60">{s.hint}</dd>}
              </div>
            );
          })}
        </dl>
      )}
      {children}
    </section>
  );
}

/** Two-state switch for the hero (online/offline, open/closed). */
export function HeroToggle<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { value: T; label: string; tone?: "on" | "off" }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-full border border-white/15 bg-white/[0.06] p-1">
      {options.map((o) => {
        const on = value === o.value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={on}
            onClick={() => onChange(o.value)}
            className={cn(
              "inline-flex h-9 items-center gap-2 rounded-full px-4 text-sm font-semibold transition-colors",
              on ? (o.tone === "off" ? "bg-white text-navy" : "bg-[#45c46c] text-[#06200f]") : "text-white/70 hover:text-white",
            )}
          >
            <span aria-hidden className={cn("h-2 w-2 rounded-full", on ? (o.tone === "off" ? "bg-subtle" : "bg-[#06200f]") : "bg-white/40")} />
            {o.label}
          </button>
        );
      })}
    </div>
  );
}
