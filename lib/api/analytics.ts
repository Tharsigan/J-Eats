import { ApiError, apiFetch, apiFetchBlob, isLive } from "./client";
import type { StatsRange } from "./cafeteria";

/**
 * Phase 6 analytics and courier performance. These read the Flask API only: in the browser
 * demo (mock mode) they return null and the pages hide those cards.
 * Every number is defined at the top of backend/analytics.py.
 */

export type AnalyticsPeriod = { from: string | null; to: string };

export type AnalyticsTotals = {
  orders: number;
  delivered: number;
  cancelled: number;
  active: number;
  revenue: number;
  foodSales: number;
  deliveryFees: number;
  discounts: number;
  commission: number;
  averageOrder: number;
  cancellationRate: number | null;
};

export type TrendDay = { date: string; orders: number; delivered: number; cancelled: number; revenue: number };
export type TopItem = { itemId: string; name: string; category: string; vendorName: string; qty: number; orders: number; revenue: number };
export type StarSummary = { average: number | null; count: number; stars: number[] };
export type KitchenTimes = {
  avgAcceptMinutes: number | null;
  avgPrepMinutes: number | null;
  avgQuotedPrepMinutes: number | null;
  withinQuotedRate: number | null;
  avgPlacedToDeliveredMinutes: number | null;
  ordersTimed: number;
};
export type DeliveryTimes = {
  deliveries: number;
  avgDeliveryMinutes: number | null;
  avgTripMinutes: number | null;
  onTimeRate: number | null;
  targetMinutes: number;
};
export type Cancellations = { total: number; reasons: { reason: string; count: number }[]; byWho: { role: string; count: number }[] };
export type Busiest = {
  byHour: { hour: string; value: number }[];
  byWeekday: { day: string; value: number }[];
  peakHour: string | null;
  peakDay: string | null;
};

/** Phase 10 additions to the admin analytics (all from the database). */
export type AnalyticsCompare = {
  period: AnalyticsPeriod;
  totals: Pick<AnalyticsTotals, "orders" | "delivered" | "cancelled" | "revenue" | "foodSales" | "averageOrder">;
  activeCustomers?: number;
  /** Relative change vs the previous period (0.25 = +25%), null when there is no base. */
  change: Record<string, number | null>;
};

export type PlatformAnalytics = {
  compare?: AnalyticsCompare | null;
  registrations?: Record<"customer" | "courier" | "cafeteria", { total: number; new: number; approved: number }>;
  retention?: { customers: number; repeatCustomers: number; repeatRate: number | null; ordersPerCustomer: number | null; retained: number | null; retentionRate: number | null };
  riders?: {
    approved: number; onlineNow: number; availableNow: number; sharingLocationNow: number; activeInPeriod: number;
    completed: number; completionRate: number | null; avgPickupMinutes: number | null; avgTripMinutes: number | null;
    acceptanceRate: number | null; offers: Record<string, number>;
  };
  finance?: {
    transactionVolume: number; walletTopups: number; cafeteriaEarnings: number; riderCashFees: number;
    refundsCompleted: number; complaintRefunds: number; refundsFailed: number;
    pendingRefunds: { count: number; amount: number }; pendingPayouts: { count: number; amount: number };
    owedToCafeterias: number; owedByCafeterias: number; walletBalances: number;
  };
  complaints?: { total: number; byStatus: Record<string, number>; avgResolutionHours: number | null } | null;
  operations?: { placed: number; accepted: number; preparing: number; ready: number; onTheWay: number; openJobs: number; readyWithoutRider: number };
  period: AnalyticsPeriod;
  totals: AnalyticsTotals;
  trend: TrendDay[];
  byVendor: { name: string; revenue: number; orders: number }[];
  topItems: TopItem[];
  topCategories: { category: string; qty: number; orders: number; revenue: number }[];
  cancellations: Cancellations;
  kitchen: KitchenTimes;
  delivery: DeliveryTimes;
  ratingsByVendor: {
    vendorId: string;
    name: string;
    orders: number;
    foodRating: number | null;
    foodCount: number;
    cleanlinessRating: number | null;
    cleanlinessCount: number;
    deliveryRating: number | null;
    deliveryCount: number;
  }[];
  customers: { active: number; new: number; returning: number; returningRate: number | null };
  busiest: Busiest;
};

export type StockTurnover = {
  itemId: string;
  name: string;
  stock: number;
  sold: number;
  restocked: number;
  wasted: number;
  adjustedDown: number;
  sellThrough: number | null;
  daysOfStockLeft: number | null;
};

export type CafeteriaAnalytics = {
  period: AnalyticsPeriod;
  totals: AnalyticsTotals;
  trend: TrendDay[];
  kitchen: KitchenTimes;
  delivery: DeliveryTimes;
  stock: { items: StockTurnover[]; sold: number; wasted: number; wasteRate: number | null };
  ratings: { food: StarSummary; cleanliness: StarSummary; delivery: StarSummary };
  topItems: TopItem[];
  cancellations: Cancellations;
  busiest: Busiest;
};

export type CourierPerformanceRow = {
  courierId: string;
  name: string;
  online: boolean;
  status: string;
  deliveries: number;
  earnings: number;
  avgDeliveryMinutes: number | null;
  avgTripMinutes: number | null;
  onTimeRate: number | null;
  targetMinutes: number;
  accepted: number;
  declined: number;
  released: number;
  acceptanceRate: number | null;
  deliveryRating: number | null;
  deliveryRatingCount: number;
  rank?: number;
};

export type CourierPerformance = CourierPerformanceRow & { period: AnalyticsPeriod; ratings: StarSummary };

export type AnalyticsRange = StatsRange | "all";
export type LeaderboardSort = "deliveries" | "onTime" | "rating" | "speed" | "acceptance" | "earnings";

export async function getPlatformAnalytics(range: AnalyticsRange = "week"): Promise<PlatformAnalytics | null> {
  if (!isLive("admin")) return null;
  return apiFetch(`/admin/analytics?range=${range}`);
}

export async function getCafeteriaAnalytics(range: AnalyticsRange = "week"): Promise<CafeteriaAnalytics | null> {
  if (!isLive("orders")) return null;
  return apiFetch(`/cafeteria/analytics?range=${range}`);
}

export async function getCourierPerformance(range: AnalyticsRange = "month"): Promise<CourierPerformance | null> {
  if (!isLive("courier")) return null;
  return apiFetch(`/courier/performance?range=${range}`);
}

export async function getCourierLeaderboard(range: AnalyticsRange = "month", sort: LeaderboardSort = "deliveries"): Promise<CourierPerformanceRow[] | null> {
  if (!isLive("admin")) return null;
  return apiFetch(`/admin/couriers/performance?range=${range}&sort=${sort}`);
}

export type CsvExport = "orders" | "ledger" | "users" | "riders" | "trend" | "payouts" | "summary";

/** Download an admin list as a CSV file (live API only). */
export async function downloadCsv(kind: CsvExport, range: AnalyticsRange = "month"): Promise<string> {
  if (!isLive("admin")) throw new ApiError(400, "CSV export works with the live API (NEXT_PUBLIC_USE_MOCKS=false).");
  let blob: Blob;
  switch (kind) {
    case "orders":
      blob = await apiFetchBlob(`/admin/orders?format=csv&range=${range}`);
      break;
    case "ledger":
      blob = await apiFetchBlob(`/admin/ledger?format=csv&range=${range}`);
      break;
    case "users":
      blob = await apiFetchBlob(`/admin/users?format=csv`);
      break;
    case "riders":
      blob = await apiFetchBlob(`/admin/couriers/performance?format=csv&range=${range}`);
      break;
    case "trend":
      blob = await apiFetchBlob(`/admin/analytics?format=csv&range=${range}`);
      break;
    case "payouts":
      blob = await apiFetchBlob(`/admin/payouts?format=csv&range=${range}`);
      break;
    case "summary":
      blob = await apiFetchBlob(`/admin/analytics?format=csv&report=summary&range=${range}`);
      break;
  }
  const name = `j-eats-${kind}-${range}.csv`;
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return name;
}

export function pct(rate: number | null | undefined) {
  return rate === null || rate === undefined ? "—" : `${Math.round(rate * 100)}%`;
}

export function mins(value: number | null | undefined) {
  return value === null || value === undefined ? "—" : `${value} min`;
}
