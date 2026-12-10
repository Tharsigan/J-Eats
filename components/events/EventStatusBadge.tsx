import type { EventStatus } from "@/lib/api/events";
import { cn } from "@/lib/utils";

const STYLE: Record<EventStatus, { label: string; className: string }> = {
  pending: { label: "Pending", className: "bg-amber-100 text-amber-800 dark:bg-amber-400/15 dark:text-amber-200" },
  approved: { label: "Approved", className: "bg-emerald-100 text-emerald-800 dark:bg-emerald-400/15 dark:text-emerald-200" },
  rejected: { label: "Rejected", className: "bg-rose-100 text-rose-700 dark:bg-rose-400/15 dark:text-rose-200" },
  cancelled: { label: "Cancelled", className: "bg-slate-200 text-slate-700 dark:bg-slate-400/15 dark:text-slate-200" },
  completed: { label: "Completed", className: "bg-blue-100 text-blue-800 dark:bg-blue-400/15 dark:text-blue-200" },
};

export function EventStatusBadge({ status, className }: { status: EventStatus; className?: string }) {
  const s = STYLE[status];
  return (
    <span className={cn("inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wide", s.className, className)}>
      {s.label}
    </span>
  );
}
