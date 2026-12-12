import { buttonClass, Button } from "@/components/ui/Button";
import { cn, formatRs } from "@/lib/utils";
import type { MenuItem } from "@/lib/types";
import { ratingInfo } from "@/lib/rating";
import { Clock, Plus, Star, UtensilsCrossed } from "lucide-react";
import Image from "next/image";
import Link from "next/link";

/**
 * Food card in two shapes: `tile` (photo on top, for grids) and `row`
 * (photo on the left, for the homepage's popular strip).
 */
export function FoodCard({
  item,
  vendorName,
  href,
  onAdd,
  layout = "tile",
}: {
  item: MenuItem;
  vendorName?: string;
  href?: string;
  onAdd?: () => void;
  layout?: "tile" | "row";
}) {
  const to = href ?? `/food/${item.id}`;
  const soldOut = item.stock === 0 || !item.available;
  const low = !soldOut && item.stock < 5;
  const row = layout === "row";
  const rating = ratingInfo(item);

  const action = soldOut ? (
    <span className="rounded-full bg-surface-2 px-4 py-2 text-[13px] font-semibold text-muted">Unavailable</span>
  ) : onAdd ? (
    <Button size={row ? "md" : "sm"} type="button" onClick={onAdd} aria-label={`Add ${item.name} to cart`}>
      <Plus aria-hidden className="h-4 w-4" /> Add
    </Button>
  ) : (
    <Link href={to} className={buttonClass({ size: row ? "md" : "sm" })} aria-label={`Add ${item.name} to cart`}>
      <Plus aria-hidden className="h-4 w-4" /> Add
    </Link>
  );

  const stockLine = (
    <span className={cn("inline-flex items-center gap-1.5 text-xs font-semibold", soldOut ? "text-danger" : low ? "text-warn" : "text-brand")}>
      <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />
      {soldOut ? "Sold out" : low ? `Low stock · ${item.stock} left` : "Available"}
    </span>
  );

  return (
    <article
      className={cn(
        "group flex h-full overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow)] transition-[box-shadow,border-color] duration-200 hover:border-border-strong hover:shadow-[var(--shadow-raised)]",
        row ? "flex-row gap-4 p-2" : "flex-col",
      )}
    >
      <Link
        href={to}
        className={cn(
          "media-zoom relative block shrink-0 overflow-hidden bg-surface-2",
          row ? "min-h-36 w-32 self-stretch rounded-xl sm:w-40" : "aspect-[4/3]",
        )}
        tabIndex={-1}
        aria-hidden
      >
        <Image
          src={item.image}
          alt=""
          fill
          sizes={row ? "176px" : "(min-width: 1280px) 22vw, (min-width: 640px) 45vw, 100vw"}
          className={cn("object-cover", soldOut && "grayscale-[60%]")}
        />
        {!row && item.tags[0] && (
          <span className="absolute left-3 top-3 rounded-full bg-white/95 px-2.5 py-0.5 text-[11px] font-semibold text-[#0f1d3a] shadow-sm">
            {item.tags[0]}
          </span>
        )}
        {soldOut && (
          <span className="absolute inset-0 grid place-items-center bg-[rgba(9,22,50,0.45)] font-display text-sm font-bold uppercase tracking-[0.12em] text-white">
            Sold out
          </span>
        )}
      </Link>

      {row ? (
        <div className="flex min-w-0 flex-1 flex-col py-2 pr-2">
          <h3 className="text-[1.0625rem] font-extrabold leading-snug">
            <Link href={to} className="hover:text-brand">
              {item.name}
            </Link>
          </h3>
          {vendorName && (
            <p className="mt-1 inline-flex items-center gap-1.5 text-sm text-muted">
              <UtensilsCrossed aria-hidden className="h-3.5 w-3.5" /> {vendorName}
            </p>
          )}
          <p className="mt-1.5 inline-flex items-center gap-1 text-sm" title={rating.note}>
            <Star aria-hidden className={cn("h-4 w-4", rating.rated ? "fill-star text-star" : "text-subtle")} />
            <span className="font-semibold">{rating.value}</span>
            {rating.rated && <span className="text-muted">/ 5</span>}
            {item.reviewCount > 0 && <span className="text-muted">({item.reviewCount})</span>}
            <span className="sr-only">. {rating.note}</span>
          </p>
          <div className="mt-1">{stockLine}</div>
          <div className="mt-auto flex items-center justify-between gap-2 pt-3">
            <p className="num font-display text-xl font-bold">{formatRs(item.price)}</p>
            {action}
          </div>
        </div>
      ) : (
        <div className="flex flex-1 flex-col p-4">
          <div className="flex items-center justify-between gap-2 text-xs text-muted">
            <span className="inline-flex min-w-0 items-center gap-1.5 truncate font-medium">
              <UtensilsCrossed aria-hidden className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate">{vendorName}</span>
            </span>
            <span
              className="inline-flex shrink-0 items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 font-semibold text-text"
              title={rating.note}
            >
              <Star aria-hidden className={cn("h-3.5 w-3.5", rating.rated ? "fill-star text-star" : "text-subtle")} />
              {rating.rated && <span className="sr-only">Rated</span>}
              {rating.value}
              {rating.rated && <span className="font-medium text-muted">/5</span>}
              <span className="sr-only">. {rating.note}</span>
            </span>
          </div>
          <h3 className="mt-1.5 line-clamp-2 min-h-[2.75rem] text-base font-extrabold leading-snug">
            <Link href={to} className="hover:text-brand focus-visible:text-brand">
              {item.name}
            </Link>
          </h3>
          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
            <span className="inline-flex items-center gap-1 text-muted">
              <Clock aria-hidden className="h-3.5 w-3.5" />
              {item.prepMinutes[0]}–{item.prepMinutes[1]} min
            </span>
            {stockLine}
          </div>
          <div className="mt-auto flex items-center justify-between gap-2 pt-4">
            <p className="num font-display text-lg font-bold">{formatRs(item.price)}</p>
            {action}
          </div>
        </div>
      )}
    </article>
  );
}
