import { Badge } from "@/components/ui/Badge";
import type { OrderStatus } from "@/lib/types";
import { statusLabel } from "@/lib/utils";

export function OrderStatusBadge({ status, className }: { status: OrderStatus; className?: string }) {
  const tone =
    status === "cancelled" ? "danger" : status === "delivered" ? "soft" : status === "placed" ? "warn" : "info";
  return (
    <Badge tone={tone} dot={status !== "delivered" && status !== "cancelled"} className={className}>
      {status === "delivered" ? "Completed" : statusLabel(status)}
    </Badge>
  );
}
