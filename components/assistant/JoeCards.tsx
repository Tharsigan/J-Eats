import { OrderStatusBadge } from "@/components/orders/OrderStatusBadge";
import type { AssistantAction, AssistantCard } from "@/lib/types";
import { cn, formatRs } from "@/lib/utils";
import { Clock, Store, Wallet } from "lucide-react";
import Image from "next/image";
import Link from "next/link";

/** Only app paths: the server picks them from an allow-list, and this check stops anything else. */
function safeHref(href?: string | null) {
  return href && href.startsWith("/") && !href.startsWith("//") ? href : undefined;
}

function Shell({ href, children, onNavigate }: { href?: string; children: React.ReactNode; onNavigate?: () => void }) {
  const cls = "flex items-center gap-3 rounded-2xl border border-border bg-surface p-3 text-sm";
  const link = safeHref(href);
  return link ? (
    <Link href={link} onClick={onNavigate} className={cn(cls, "transition hover:border-brand/40")}>
      {children}
    </Link>
  ) : (
    <div className={cls}>{children}</div>
  );
}

export function JoeCard({ card, onNavigate }: { card: AssistantCard; onNavigate?: () => void }) {
  switch (card.kind) {
    case "item":
      return (
        <Shell href={card.href} onNavigate={onNavigate}>
          <span className="relative h-12 w-12 shrink-0 overflow-hidden rounded-xl">
            <Image src={card.image} alt="" fill sizes="48px" className="object-cover" />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate font-semibold">{card.name}</span>
            <span className="block truncate text-xs text-muted">{card.vendorName}</span>
            {card.allergens && <span className="block truncate text-[11px] text-muted">{card.allergens}</span>}
          </span>
          <span className="text-right">
            <span className="block font-semibold">{formatRs(card.price)}</span>
            <span className={cn("block text-[11px] font-semibold", card.available ? "text-brand" : "text-rose-600")}>
              {card.available ? "Available" : "Sold out"}
            </span>
          </span>
        </Shell>
      );
    case "order":
      return (
        <Shell href={card.href} onNavigate={onNavigate}>
          <span className="min-w-0 flex-1">
            <span className="block font-semibold">{card.id}</span>
            <span className="block truncate text-xs text-muted">{card.vendorName}</span>
          </span>
          <span className="flex flex-col items-end gap-1">
            <OrderStatusBadge status={card.status} className="px-2 py-0.5 text-[11px]" />
            <span className="text-xs font-semibold">{formatRs(card.total)}</span>
          </span>
        </Shell>
      );
    case "vendor":
      return (
        <Shell href={card.href ?? undefined} onNavigate={onNavigate}>
          <Store className="h-5 w-5 shrink-0 text-brand" />
          <span className="min-w-0 flex-1">
            <span className="block truncate font-semibold">{card.name}</span>
            <span className="block truncate text-xs text-muted">{card.location}</span>
          </span>
          <span className="text-right text-xs">
            <span className={cn("block font-semibold", card.openNow ? "text-brand" : "text-rose-600")}>
              {card.openNow ? "Open" : "Closed"}
            </span>
            {card.openNow && card.waitMinutes != null && (
              <span className="inline-flex items-center gap-1 text-muted">
                <Clock className="h-3 w-3" /> {card.waitMinutes} min
              </span>
            )}
          </span>
        </Shell>
      );
    case "wallet":
      return (
        <Shell href={card.href} onNavigate={onNavigate}>
          <Wallet className="h-5 w-5 shrink-0 text-brand" />
          <span className="flex-1 font-semibold">Wallet balance</span>
          <span className="font-semibold">{formatRs(card.balance)}</span>
        </Shell>
      );
    case "payment":
      return (
        <Shell>
          <span className="min-w-0 flex-1">
            <span className="block font-semibold capitalize">{card.purpose ?? "Payment"}</span>
            <span className="block text-xs capitalize text-muted">{card.status}</span>
          </span>
          {card.amount != null && <span className="font-semibold">{formatRs(card.amount)}</span>}
        </Shell>
      );
  }
}

export function JoeActions({ actions, onNavigate }: { actions: AssistantAction[]; onNavigate?: () => void }) {
  const safe = actions.filter((a) => safeHref(a.href));
  if (!safe.length) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {safe.map((a) => (
        <Link
          key={a.href}
          href={a.href}
          onClick={onNavigate}
          className="rounded-full border border-brand/40 px-3 py-1.5 text-xs font-semibold text-brand hover:bg-brand/10"
        >
          {a.label}
        </Link>
      ))}
    </div>
  );
}
