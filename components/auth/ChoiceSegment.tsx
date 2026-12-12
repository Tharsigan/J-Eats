"use client";

import { cn } from "@/lib/utils";
import type { LucideIcon } from "lucide-react";

/**
 * A segmented choice with a sliding thumb, for small sets inside a form
 * (customer type, delivery mode). Each option is a toggle button.
 */
export function ChoiceSegment<T extends string>({
  value,
  onChange,
  options,
  label,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string; icon?: LucideIcon }[];
  label?: string;
}) {
  const index = Math.max(0, options.findIndex((o) => o.value === value));
  const n = options.length;
  return (
    <div role="group" aria-label={label} className="choice-seg" style={{ gridTemplateColumns: `repeat(${n}, minmax(0, 1fr))` }}>
      <span
        aria-hidden
        className="choice-seg-thumb"
        style={{
          width: `calc((100% - 0.6rem - ${(n - 1) * 0.25}rem) / ${n})`,
          transform: `translateX(calc(${index} * (100% + 0.25rem)))`,
        }}
      />
      {options.map((opt) => {
        const Icon = opt.icon;
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            aria-pressed={active}
            onClick={() => onChange(opt.value)}
            className={cn(
              "relative z-10 flex min-h-11 items-center justify-center gap-1.5 rounded-[0.7rem] px-2 py-2 text-center text-[12.5px] font-semibold leading-tight transition-colors duration-200 sm:text-[13px]",
              active ? "text-[var(--auth-ink)]" : "text-[var(--auth-ink-faint)] hover:text-[var(--auth-ink)]",
            )}
          >
            {Icon && <Icon aria-hidden className={cn("h-4 w-4 shrink-0", active && "text-[var(--auth-green)]")} />}
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}
