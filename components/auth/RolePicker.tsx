"use client";

import { cn } from "@/lib/utils";
import { roleByKey } from "@/components/auth/roles";
import { ArrowRight, Check } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, type KeyboardEvent } from "react";

export type RolePickerItem = {
  key: string;
  /** Picks the colour family: customer, rider, cafeteria or admin. */
  tone: "customer" | "rider" | "cafeteria" | "admin";
  title: string;
  tagline: string;
  description: string;
  href: string;
  /** e.g. "ID required". */
  badge?: string;
  /** Text on the continue button when this role is chosen. */
  cta: string;
};

/**
 * Role selection as a radio group of cards. Choosing a card selects it (arrow keys move
 * between cards); the continue button, Enter or a double-click opens that role's page.
 */
export function RolePicker({
  items,
  label,
  defaultKey,
  layout = "grid",
}: {
  items: RolePickerItem[];
  label: string;
  defaultKey?: string;
  /** grid: 2×2 cards (sign-in). list: full-width rows (registration). */
  layout?: "grid" | "list";
}) {
  const list = layout === "list";
  const router = useRouter();
  const [selected, setSelected] = useState(defaultKey ?? items[0].key);
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const current = items.find((i) => i.key === selected) ?? items[0];

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const keys: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
    if (event.key in keys) {
      event.preventDefault();
      const next = (index + keys[event.key] + items.length) % items.length;
      setSelected(items[next].key);
      refs.current[next]?.focus();
    } else if (event.key === "Enter") {
      event.preventDefault();
      router.push(items[index].href);
    }
  }

  return (
    <div>
      <div role="radiogroup" aria-label={label} className={cn("grid grid-cols-1 gap-3", !list && "min-[420px]:grid-cols-2")}>
        {items.map((item, index) => {
          const Icon = roleByKey(item.tone).icon;
          const checked = item.key === selected;
          return (
            <button
              key={item.key}
              ref={(el) => {
                refs.current[index] = el;
              }}
              type="button"
              role="radio"
              aria-checked={checked}
              tabIndex={checked ? 0 : -1}
              data-tone={item.tone}
              onClick={() => setSelected(item.key)}
              onDoubleClick={() => router.push(item.href)}
              onKeyDown={(e) => onKeyDown(e, index)}
              className={cn("role-card auth-enter flex items-start gap-3.5 p-4", list ? "sm:items-center sm:gap-4 sm:p-5" : "min-[420px]:min-h-[9.5rem] min-[420px]:flex-col min-[420px]:gap-0 sm:p-5", `auth-enter-${Math.min(index + 1, 4)}`)}
            >
              <Icon aria-hidden className={cn("role-watermark hidden", !list && "min-[420px]:block")} strokeWidth={1.5} />
              <span className={cn("flex shrink-0 items-start justify-between gap-3", !list && "min-[420px]:w-full")}>
                <span className="role-medallion">
                  <Icon className="h-[1.3rem] w-[1.3rem]" strokeWidth={2} />
                </span>
                <span className={cn("role-check hidden", !list && "min-[420px]:grid")} aria-hidden>
                  <Check className="h-3.5 w-3.5" strokeWidth={3} />
                </span>
              </span>
              <span className={cn("flex min-w-0 flex-1 flex-col", !list && "min-[420px]:mt-4 min-[420px]:w-full")}>
              <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="font-display text-[1.05rem] font-bold tracking-[-0.01em] text-[var(--auth-ink)]">{item.title}</span>
                {item.badge && (
                  <span className="rounded-full bg-[var(--tone-soft)] px-2 py-0.5 text-[10.5px] font-semibold text-[var(--tone)]">
                    {item.badge}
                  </span>
                )}
              </span>
              <span className="mt-0.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-[var(--tone)]">{item.tagline}</span>
              <span className={cn("mt-1.5 text-[13px] leading-snug text-[var(--auth-ink-soft)]", !list && "min-[420px]:mt-2")}>{item.description}</span>
              </span>
              <span className={cn("role-check mt-1", list ? "sm:mt-0" : "min-[420px]:hidden")} aria-hidden>
                <Check className="h-3.5 w-3.5" strokeWidth={3} />
              </span>
            </button>
          );
        })}
      </div>

      <Link href={current.href} className="auth-primary auth-enter auth-enter-4 mt-5" data-tone={current.tone}>
        <span key={current.key} className="auth-enter">
          {current.cta}
        </span>
        <ArrowRight className="h-[1.1rem] w-[1.1rem]" />
      </Link>
    </div>
  );
}
