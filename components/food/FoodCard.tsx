import { Button } from "@/components/ui/Button";
import { cn, formatRs } from "@/lib/utils";
import type { MenuItem } from "@/lib/types";
import { Clock, Plus, Star } from "lucide-react";
import Image from "next/image";
import Link from "next/link";

export function FoodCard({
  item,
  vendorName,
  href,
  onAdd,
}: {
  item: MenuItem;
  vendorName?: string;
  href?: string;
  onAdd?: () => void;
}) {
  const to = href ?? `/food/${item.id}`;
  const soldOut = item.stock === 0 || !item.available;
  const low = !soldOut && item.stock < 5;
  return (
    <article className="group flex h-full flex-col overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow)] transition-[box-shadow,border-color] duration-200 hover:border-border-strong hover:shadow-[var(--shadow-raised)]">
      <Link href={to} className="media-zoom relative block aspect-[4/3] overflow-hidden bg-surface-2" tabIndex={-1} aria-hidden>
        <Image
          src={item.image}
          alt=""
          fill
          sizes="(min-width: 1280px) 22vw, (min-width: 640px) 45vw, 100vw"
          className={cn("object-cover", soldOut && "grayscale-[60%]")}
        />
        {item.tags[0] && (
          <span className="absolute left-3 top-3 rounded-md bg-white/95 px-2 py-0.5 text-[11px] font-semibold text-[#0f1d3a] shadow-sm">
            {item.tags[0]}
          </span>
        )}
        {soldOut && (
          <span className="absolute inset-0 grid place-items-center bg-[rgba(9,22,50,0.45)] font-display text-sm font-bold uppercase tracking-[0.12em] text-white">
            Sold out
          </span>
        )}
      </Link>
      <div className="flex flex-1 flex-col p-4">
        <div className="flex items-center justify-between gap-2 text-xs text-muted">
          <span className="truncate font-medium">{vendorName}</span>
          <span className="inline-flex shrink-0 items-center gap-1 font-semibold text-text">
            <Star aria-hidden className="h-3.5 w-3.5 fill-star text-star" />
            <span className="sr-only">Rated</span>
            {item.rating.toFixed(1)}
          </span>
        </div>
        <h3 className="mt-1.5 text-[15px] font-bold leading-snug">
          <Link href={to} className="hover:text-brand focus-visible:text-brand">
            {item.name}
          </Link>
        </h3>
        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
          <span className="inline-flex items-center gap-1 text-muted">
            <Clock aria-hidden className="h-3.5 w-3.5" />
            {item.prepMinutes[0]}–{item.prepMinutes[1]} min
          </span>
          <span className={cn("inline-flex items-center gap-1.5 font-semibold", soldOut ? "text-danger" : low ? "text-warn" : "text-brand")}>
            <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />
            {soldOut ? "Sold Out 0" : low ? `Low Stock ${item.stock}` : `Available ${item.stock}`}
          </span>
        </div>
        <div className="mt-auto flex items-center justify-between gap-2 pt-4">
          <p className="num font-display text-lg font-bold">{formatRs(item.price)}</p>
          {soldOut ? (
            <span className="rounded-lg bg-surface-2 px-3 py-2 text-[13px] font-semibold text-muted">Unavailable</span>
          ) : onAdd ? (
            <Button size="sm" variant="soft" type="button" onClick={onAdd} aria-label={`Add ${item.name} to cart`}>
              <Plus aria-hidden className="h-4 w-4" /> Add to Cart
            </Button>
          ) : (
            <Link
              href={to}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-brand-soft px-3.5 text-[13px] font-semibold text-brand transition-colors hover:bg-[color-mix(in_srgb,var(--brand)_20%,transparent)]"
            >
              <Plus aria-hidden className="h-4 w-4" /> Add to Cart
            </Link>
          )}
        </div>
      </div>
    </article>
  );
}
