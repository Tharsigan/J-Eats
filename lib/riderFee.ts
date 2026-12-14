/**
 * Rider fee (owner's decisions, 11 Dec 2026). Mirrors backend/rider_fee.py.
 * J Eats takes nothing: the customer pays the rider in cash at the door, one fee per cafeteria.
 * The wallet is optional (13 Dec 2026): no order needs a wallet balance and nothing is held for the
 * fee. An unpaid fee becomes an outstanding charge J Eats collects (backend/charges.py).
 *
 * RIDER_FEES are the starting rates only. Admins edit the live rates (migration 017), which the
 * screens read from the settings (`riderFees`, `myRiderFee`); every change is recorded.
 */
import type { CustomerSubRole, FeeBreakdown, FeeRate, WeatherMode } from "./types";

/** Starting rates (normal / rainy). */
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

/** The most an admin may set (backend MAX_FEE). */
export const MAX_RIDER_FEE = 100;

export type RateTable = Record<CustomerSubRole, { normal: number; rainy: number }>;

/** A rate list from the settings as a table, falling back to the starting rates. */
export function rateTable(rates?: FeeRate[] | null): RateTable {
  const out: RateTable = { ...RIDER_FEES };
  for (const r of rates ?? []) if (r.category in out) out[r.category] = { normal: r.normal, rainy: r.rainy };
  return out;
}

/** The fee and its parts for a customer category now. No category recorded counts as student. */
export function riderFeeQuote(subRole: CustomerSubRole | undefined | null, weather: WeatherMode | undefined, table: RateTable = RIDER_FEES): FeeBreakdown {
  const category: CustomerSubRole = subRole && subRole in table ? subRole : "student";
  const row = table[category];
  const mode: WeatherMode = weather === "rainy" ? "rainy" : "normal";
  const final = mode === "rainy" ? row.rainy : row.normal;
  return { category, weather: mode, normal: row.normal, rainSurcharge: final - row.normal, final };
}

export function riderFeeFor(subRole: CustomerSubRole | undefined | null, weather: WeatherMode | undefined, table: RateTable = RIDER_FEES): number {
  return riderFeeQuote(subRole, weather, table).final;
}

/** Why a pair of rates can't be saved, or null (same rules as the API). */
export function rateProblem(normal: number, rainy: number): string | null {
  if (!Number.isFinite(normal) || !Number.isFinite(rainy)) return "Enter a normal and a rainy fee for every category.";
  if (!Number.isInteger(normal) || !Number.isInteger(rainy)) return "Delivery fees must be whole rupees.";
  if (normal < 0) return "Delivery fees cannot be negative.";
  if (rainy < normal) return "The rainy fee can't be lower than the normal fee.";
  if (rainy > MAX_RIDER_FEE) return `Delivery fees can be up to Rs. ${MAX_RIDER_FEE}.`;
  return null;
}

/** "Rs. 30 (Rs. 20 + Rs. 10 rain)" style text for a saved breakdown. */
export function feeBreakdownText(b: FeeBreakdown, formatRs: (n: number) => string): string {
  return b.rainSurcharge > 0 ? `${formatRs(b.final)} (${formatRs(b.normal)} + ${formatRs(b.rainSurcharge)} rain)` : formatRs(b.final);
}
