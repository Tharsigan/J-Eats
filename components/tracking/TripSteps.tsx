"use client";

import { tripSteps, type TripInput } from "@/lib/tracking/mapModel";
import { cn } from "@/lib/utils";
import { Check } from "lucide-react";

/** Kitchen -> rider to the canteen -> picked up -> on the way: one row the customer and rider both read. */
export function TripSteps(props: TripInput & { className?: string }) {
  const steps = tripSteps(props);
  return (
    <ol className={cn("grid grid-cols-4 gap-1.5", props.className)} aria-label="Delivery progress">
      {steps.map((s) => (
        <li key={s.key} className="min-w-0" aria-current={s.state === "now" ? "step" : undefined}>
          <span
            className={cn(
              "block h-1.5 rounded-full",
              s.state === "done" ? "bg-text" : s.state === "now" ? "animate-pulse bg-text/60" : "bg-border",
            )}
          />
          <span
            className={cn(
              "mt-1.5 flex items-center gap-1 truncate text-[11px] leading-tight",
              s.state === "next" ? "text-muted" : "font-semibold text-text",
            )}
          >
            {s.state === "done" && <Check aria-hidden className="h-3 w-3 shrink-0" />}
            <span className="truncate">{s.label}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}
