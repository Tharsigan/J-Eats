/**
 * Rider fee (owner's decisions, 11 Dec 2026). Mirrors backend/rider_fee.py.
 * J Eats takes nothing: the customer pays the rider in cash at the door, one fee per cafeteria.
 * The wallet must hold the fee as a guarantee until 24 hours after delivery.
 */
import type { CustomerSubRole, WeatherMode } from "./types";

export const RIDER_FEES: Record<CustomerSubRole, { normal: number; rainy: number }> = {
  student: { normal: 20, rainy: 30 },
  academic: { normal: 50, rainy: 60 },
  "non-academic": { normal: 10, rainy: 30 },
};

export const RIDER_FEE_CATEGORY: Record<CustomerSubRole, string> = {
  student: "Student",
  academic: "Lecturer / academic staff",
  "non-academic": "Non-academic staff",
};

/** No category recorded counts as student. */
export function riderFeeFor(subRole: CustomerSubRole | undefined | null, weather: WeatherMode | undefined): number {
  const row = RIDER_FEES[subRole ?? "student"] ?? RIDER_FEES.student;
  return weather === "rainy" ? row.rainy : row.normal;
}
