import type { MenuItem } from "./types";

/**
 * How a menu item's rating reads on cards and the item page.
 *
 * The demo canteens' items carry a seeded demonstration rating (4.1 to 5.0,
 * backend/demo_canteens.py) with no reviews behind it: reviewCount stays 0 and
 * the first genuine review replaces it (the running average weighs the old
 * value by reviewCount). An item with no rating at all reads "New".
 */
export function ratingInfo(item: Pick<MenuItem, "rating" | "reviewCount">) {
  if (!(item.rating > 0)) return { rated: false, value: "New", note: "Not rated yet" } as const;
  const value = item.rating.toFixed(1);
  if (item.reviewCount === 0) return { rated: true, value, note: "Demonstration rating" } as const;
  return {
    rated: true,
    value,
    note: `From ${item.reviewCount} customer review${item.reviewCount === 1 ? "" : "s"}`,
  } as const;
}
