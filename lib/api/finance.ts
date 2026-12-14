/**
 * Money screens: admin finance (summary, ledger check, rider payouts, cafeteria settlements and commission,
 * promo codes) and the cafeteria's own earnings. These read the real money ledger in MariaDB, so they need
 * the Flask API; the browser demo has no ledger of its own and says so.
 */
import type { Refund, RiderCompensation, RiderFeeClaim, RiderFeeClaimSummary } from "../types";
import { ApiError, apiFetch, isLive } from "./client";

const NEEDS_API = "Finance needs the J Eats API. Run the Flask server and set NEXT_PUBLIC_USE_MOCKS=false.";

function needsApi(feature: "admin" | "cafeteria") {
  if (!isLive(feature)) throw new ApiError(501, NEEDS_API);
}

export type FinanceRange = "today" | "week" | "month" | "all";

export type FinanceSummary = {
  range: FinanceRange;
  since?: string;
  sales: { total: number; online: number; cash: number; deliveredOrders: number };
  commission: number;
  deliveryFees: number;
  /** Not J Eats money: rider fees customers paid riders in cash, and discounts cafeterias gave (orders from 11 Dec 2026). */
  riderFeesCash?: number;
  cafeteriaDiscounts?: number;
  discounts: number;
  /** J Eats' own income: commission only (0 while commission is off). */
  platformRevenue: number;
  /** Delivery fees + commission − discounts − rider pay, on delivered orders. Below 0: J Eats paid in. */
  platformNet: number;
  commissionEnabled: boolean;
  refunds: number;
  topups: number;
  riderEarnings: number;
  vendorEarnings: number;
  settlements: number;
  withdrawals: number;
  donations: number;
  balances: {
    customerWallets: number;
    riderWallets: number;
    owedToCafeterias: number;
    owedByCafeterias: number;
    platform: number;
    stalls: number;
  };
  pending: { payoutRequests: number; payoutAmount: number; cardPayments: number; cardAmount: number };
  reconciliation: { checked: number; ok: boolean; problems: number };
};

export type ReconcileProblem = {
  account: string;
  name: string | null;
  check: string;
  balance?: number;
  ledger?: number;
  difference?: number;
};
export type ReconcileResult = { checkedAt: string; checked: number; ok: boolean; problems: ReconcileProblem[] };

export type PayoutStatus = "pending" | "approved" | "rejected";
export type PayoutRequest = {
  id: string;
  courierId: string;
  courierName?: string;
  amount: number;
  status: PayoutStatus;
  bankReference?: string;
  rejectReason?: string;
  requestedAt: string;
  decidedAt?: string;
  walletBalance?: number;
};

export type VendorFinance = {
  vendorId: string;
  vendorName: string;
  /** What new orders are charged: 0 while commission is off. */
  commissionRate: number;
  /** The rate kept on file for if commission is ever turned on. */
  configuredRate: number;
  commissionEnabled: boolean;
  /** What J Eats owes the cafeteria now (negative: the cafeteria owes commission on cash sales). */
  balance: number;
  earned: number;
  commission: number;
  cashCollected: number;
  settled: number;
  deliveredOrders: number;
};

export type Settlement = {
  id: string;
  vendorId: string;
  vendorName?: string;
  amount: number;
  method: "bank" | "cash";
  reference?: string;
  note?: string;
  createdAt: string;
};

export type VendorLedgerRow = {
  id: number;
  kind: string;
  direction: "credit" | "debit";
  amount: number;
  balanceAfter: number | null;
  label?: string;
  orderId?: string;
  createdAt: string;
};

export type CafeteriaFinance = VendorFinance & { transactions: VendorLedgerRow[]; settlements: Settlement[] };

export type PromoKind = "percent" | "fixed" | "free_delivery";
export type Promo = {
  code: string;
  description: string;
  kind: PromoKind;
  value: number;
  maxDiscount?: number;
  minSubtotal: number;
  firstOrderOnly: boolean;
  perUserLimit?: number;
  maxUses?: number;
  startsAt?: string;
  endsAt?: string;
  active: boolean;
  uses: number;
  /** The cafeteria that runs and pays for the code. None: an old J Eats code, no longer accepted. */
  vendorId?: string;
  vendorName?: string;
};
export type PromoInput = Partial<Omit<Promo, "uses" | "maxDiscount" | "perUserLimit" | "maxUses" | "startsAt" | "endsAt">> & {
  maxDiscount?: number | null;
  perUserLimit?: number | null;
  maxUses?: number | null;
  startsAt?: string | null;
  endsAt?: string | null;
};

// ---------------------------------------------------------------- admin
export async function getFinanceSummary(range: FinanceRange = "month"): Promise<FinanceSummary> {
  needsApi("admin");
  return apiFetch(`/admin/finance/summary?range=${range}`);
}

/** Check every wallet, cafeteria, stall and platform balance against the ledger. */
export async function reconcileLedger(): Promise<ReconcileResult> {
  needsApi("admin");
  return apiFetch("/admin/finance/reconcile");
}

export async function listPayouts(status?: PayoutStatus): Promise<PayoutRequest[]> {
  needsApi("admin");
  return apiFetch(`/admin/payouts${status ? `?status=${status}` : ""}`);
}

/** Money leaves the rider's wallet once the admin has made the bank transfer. */
export async function approvePayout(id: string, reference?: string): Promise<PayoutRequest> {
  needsApi("admin");
  return apiFetch(`/admin/payouts/${encodeURIComponent(id)}/approve`, {
    method: "POST",
    body: JSON.stringify({ reference: reference?.trim() || undefined }),
  });
}

export async function rejectPayout(id: string, reason: string): Promise<PayoutRequest> {
  needsApi("admin");
  return apiFetch(`/admin/payouts/${encodeURIComponent(id)}/reject`, { method: "POST", body: JSON.stringify({ reason }) });
}

export async function listVendorFinance(): Promise<VendorFinance[]> {
  needsApi("admin");
  return apiFetch("/admin/vendors/finance");
}

/** Commission percent for this cafeteria's orders placed from now on. */
export async function setCommission(vendorId: string, rate: number): Promise<VendorFinance> {
  needsApi("admin");
  return apiFetch(`/admin/vendors/${encodeURIComponent(vendorId)}/commission`, { method: "PATCH", body: JSON.stringify({ rate }) });
}

/** Record a payment to a cafeteria (default: everything it is owed). */
export async function settleVendor(
  vendorId: string,
  input: { amount?: number; reference?: string; method?: "bank" | "cash"; note?: string },
): Promise<Settlement> {
  needsApi("admin");
  return apiFetch(`/admin/vendors/${encodeURIComponent(vendorId)}/settlements`, { method: "POST", body: JSON.stringify(input) });
}

export async function listSettlements(): Promise<Settlement[]> {
  needsApi("admin");
  return apiFetch("/admin/settlements");
}

export async function listPromos(): Promise<Promo[]> {
  needsApi("admin");
  return apiFetch("/admin/promos");
}

// J Eats creates no promo codes (11 Dec 2026): cafeterias do, below.

export async function updatePromo(code: string, patch: PromoInput): Promise<Promo> {
  needsApi("admin");
  return apiFetch(`/admin/promos/${encodeURIComponent(code)}`, { method: "PATCH", body: JSON.stringify(patch) });
}

// ---------------------------------------------------------------- customers
/** A cafeteria's code that customers can use right now (GET /promos, public). */
export type PublicPromo = Pick<Promo, "code" | "description" | "kind" | "value" | "maxDiscount" | "minSubtotal" | "firstOrderOnly" | "endsAt"> & {
  vendorId: string;
  vendorName: string;
};

/** Offers on the Home page: only codes a cafeteria created. The browser demo has none. */
export async function listActivePromos(): Promise<PublicPromo[]> {
  if (!isLive("orders")) return [];
  return apiFetch("/promos");
}

// ---------------------------------------------------------------- cafeteria
/** My cafeteria's promo codes: it pays for their discounts. */
export async function listMyPromos(): Promise<Promo[]> {
  needsApi("cafeteria");
  return apiFetch("/cafeteria/promos");
}

export async function createMyPromo(input: PromoInput & { code: string; description: string; kind: PromoKind }): Promise<Promo> {
  needsApi("cafeteria");
  return apiFetch("/cafeteria/promos", { method: "POST", body: JSON.stringify(input) });
}

export async function updateMyPromo(code: string, patch: PromoInput): Promise<Promo> {
  needsApi("cafeteria");
  return apiFetch(`/cafeteria/promos/${encodeURIComponent(code)}`, { method: "PATCH", body: JSON.stringify(patch) });
}

export async function getCafeteriaFinance(): Promise<CafeteriaFinance> {
  needsApi("cafeteria");
  return apiFetch("/cafeteria/finance");
}

// ---------------------------------------------------------------- rider fee reports (11 Dec 2026)
/** Riders' reports that a customer did not pay the cash fee. */
export async function listRiderFeeClaims(status?: RiderFeeClaim["status"]): Promise<RiderFeeClaim[]> {
  needsApi("admin");
  return apiFetch(`/admin/rider-fee-claims${status ? `?status=${status}` : ""}`);
}

/** Record how the charge was collected (cash with a reference, the customer's wallet, or the cafeteria) and pay the rider. */
export async function approveRiderFeeClaim(id: string, via: "cash" | "wallet" | "cafeteria", reference = "", note = ""): Promise<RiderFeeClaim> {
  needsApi("admin");
  return apiFetch(`/admin/rider-fee-claims/${encodeURIComponent(id)}/approve`, {
    method: "POST",
    body: JSON.stringify({ via, reference, note }),
  });
}

/** Confirm the customer owes the charge: their new orders pause until it is settled. */
export async function confirmRiderFeeClaim(id: string, note = ""): Promise<RiderFeeClaim> {
  needsApi("admin");
  return apiFetch(`/admin/rider-fee-claims/${encodeURIComponent(id)}/confirm`, { method: "POST", body: JSON.stringify({ note }) });
}

export async function riderFeeClaimSummary(): Promise<RiderFeeClaimSummary> {
  needsApi("admin");
  return apiFetch("/admin/rider-fee-claims/summary");
}

/** Every cancel that owed a rider: fee, compensation, cafeteria debit and rider credit status, reference. */
export async function listRiderCompensations(): Promise<RiderCompensation[]> {
  needsApi("admin");
  return apiFetch("/admin/rider-compensations");
}

export async function rejectRiderFeeClaim(id: string, note: string): Promise<RiderFeeClaim> {
  needsApi("admin");
  return apiFetch(`/admin/rider-fee-claims/${encodeURIComponent(id)}/reject`, { method: "POST", body: JSON.stringify({ note }) });
}

/** Every refund with its source and status. Card refunds wait for staff to send them from the gateway. */
export async function listRefunds(status?: Refund["status"]): Promise<Refund[]> {
  needsApi("admin");
  return apiFetch(`/admin/refunds${status ? `?status=${status}` : ""}`);
}

/** Staff sent a card refund from the gateway's merchant portal: record its reference. */
export async function markRefundSent(id: string, reference: string): Promise<Refund> {
  needsApi("admin");
  return apiFetch(`/admin/refunds/${encodeURIComponent(id)}/sent`, { method: "POST", body: JSON.stringify({ reference }) });
}

export async function markRefundFailed(id: string, reason: string): Promise<Refund> {
  needsApi("admin");
  return apiFetch(`/admin/refunds/${encodeURIComponent(id)}/failed`, { method: "POST", body: JSON.stringify({ reason }) });
}
