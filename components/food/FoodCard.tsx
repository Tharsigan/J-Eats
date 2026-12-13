import { buttonClass, Button } from "@/components/ui/Button";
import { cn, formatRs } from "@/lib/utils";
import type { MenuItem } from "@/lib/types";
import { ratingInfo } from "@/lib/rating";
import { Clock, Plus, Star, UtensilsCrossed } from "lucide-react";
import { SafeImage } from "@/components/ui/SafeImage";
import Link from "next/link";

/**
 * Food card in two shapes: `tile` (photo on top, for grids) and `row`
 * (photo on the left, for the homepage's popular strip). `compact` makes a
 * tile smaller for dense grids (Explore Food at 4+ per row, two per row on phones).
 */
export function FoodCard({
  item,
  vendorName,
  href,
  onAdd,
  layout = "tile",
  compact = false,
}: {
  item: MenuItem;
  vendorName?: string;
  href?: string;
  onAdd?: () => void;
  layout?: "tile" | "row";
  compact?: boolean;
}) {
  const to = href ?? `/food/${item.id}`;
  const soldOut = item.stock === 0 || !item.available;
  const low = !soldOut && item.stock < 5;
  const row = layout === "row";
  const small = compact && !row;
  const rating = ratingInfo(item);

  const action = soldOut ? (
    <span className={cn("rounded-full bg-surface-2 font-semibold text-muted", small ? "px-2.5 py-1.5 text-xs" : "px-4 py-2 text-[13px]")}>
      Unavailable
    </span>
  ) : onAdd ? (
    <Button
      size={row ? "md" : "sm"}
      type="button"
      onClick={onAdd}
      aria-label={`Add ${item.name} to cart`}
      className={small ? "!h-8 !gap-1 !px-2.5 !text-xs" : undefined}
    >
      <Plus aria-hidden className={small ? "h-3.5 w-3.5" : "h-4 w-4"} /> Add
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
          row ? "min-h-36 w-32 self-stretch rounded-xl sm:w-40" : small ? "aspect-[16/11]" : "aspect-[4/3]",
        )}
        tabIndex={-1}
        aria-hidden
      >
        <SafeImage
          src={item.image}
          alt=""
          fill
          sizes={row ? "176px" : small ? "(min-width: 1024px) 20vw, (min-width: 768px) 30vw, 50vw" : "(min-width: 1280px) 22vw, (min-width: 640px) 45vw, 100vw"}
          className={cn("object-cover", soldOut && "grayscale-[60%]")}
        />
        {!row && item.tags[0] && (
          <span className="absolute left-2.5 top-2.5 max-w-[calc(100%-1.25rem)] truncate rounded-full bg-white/95 px-2.5 py-0.5 text-[11px] font-semibold text-[#0f1d3a] shadow-sm">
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
        <div className={cn("flex flex-1 flex-col", small ? "p-2.5 sm:p-3" : "p-4")}>
          <div className={cn("flex items-center justify-between gap-2 text-muted", small ? "text-[11px]" : "text-xs")}>
            <span className="inline-flex min-w-0 items-center gap-1.5 truncate font-medium">
              <UtensilsCrossed aria-hidden className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate">{vendorName}</span>
            </span>
            <span
              className={cn("inline-flex shrink-0 items-center gap-1 rounded-full bg-surface-2 py-0.5 font-semibold text-text", small ? "px-1.5" : "px-2")}
              title={rating.note}
            >
              <Star aria-hidden className={cn("h-3.5 w-3.5", rating.rated ? "fill-star text-star" : "text-subtle")} />
              {rating.rated && <span className="sr-only">Rated</span>}
              {rating.value}
              {rating.rated && <span className={cn("font-medium text-muted", small && "hidden sm:inline")}>/5</span>}
              <span className="sr-only">. {rating.note}</span>
            </span>
          </div>
          <h3
            className={cn(
              "line-clamp-2 font-extrabold leading-snug",
              small ? "mt-1 min-h-[2.5rem] text-sm" : "mt-1.5 min-h-[2.75rem] text-base",
            )}
          >
            <Link href={to} className="hover:text-brand focus-visible:text-brand">
              {item.name}
            </Link>
          </h3>
          <div className={cn("flex flex-wrap items-center gap-x-3 gap-y-1", small ? "mt-1 text-[11px]" : "mt-2 text-xs")}>
            <span className="inline-flex items-center gap-1 text-muted">
              <Clock aria-hidden className="h-3.5 w-3.5" />
              {item.prepMinutes[0]}–{item.prepMinutes[1]} min
            </span>
            {stockLine}
          </div>
          <div className={cn("mt-auto flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5", small ? "pt-2.5" : "pt-4")}>
            <p className={cn("num font-display font-bold", small ? "text-base" : "text-lg")}>{formatRs(item.price)}</p>
            {action}
          </div>
        </div>
      )}
    </article>
  );
}
