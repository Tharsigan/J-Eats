import type { EventStatus } from "@/lib/api/events";
import { cn } from "@/lib/utils";

const STYLE: Record<EventStatus, { label: string; className: string }> = {
  pending: { label: "Pending", className: "bg-warn-soft text-warn" },
  approved: { label: "Approved", className: "bg-brand-soft text-brand" },
  rejected: { label: "Rejected", className: "bg-danger-soft text-danger" },
  cancelled: { label: "Cancelled", className: "bg-surface-2 text-muted" },
  completed: { label: "Completed", className: "bg-blue-soft text-blue" },
};

export function EventStatusBadge({ status, className }: { status: EventStatus; className?: string }) {
  const s = STYLE[status];
  return (
    <span className={cn("inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wide", s.className, className)}>
      {s.label}
    </span>
  );
}
