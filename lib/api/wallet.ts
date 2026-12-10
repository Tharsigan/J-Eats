import { readDb, writeDb } from "../mock-db/db";
import { addLedger, logEvent, notify, walletFor, walletTxn } from "../mock-db/events";
import type { Wallet } from "../types";
import { delay, formatRs } from "../utils";
import { ApiError, apiFetch, goToCheckout, isLive, requireSession, type GatewayCheckout, type GatewayMode } from "./client";

export const TOPUP_MIN = 100;
export const TOPUP_MAX = 50_000;

/**
 * Whether online payments (card orders, online top-ups) can be used: readable by any signed-in user.
 * The browser demo has no gateway; its pages say "demo" instead (see paymentMode).
 */
export async function getPaymentConfig(): Promise<{ paymentGateway: GatewayMode }> {
  if (!isLive("wallet") && !isLive("orders")) return { paymentGateway: "unavailable" };
  const res = await apiFetch<{ mode: GatewayMode; available: boolean }>("/payments/config");
  return { paymentGateway: res.mode };
}

export async function getWallet(): Promise<Wallet> {
  if (!isLive("wallet")) {
    await delay(60);
    const { userId } = requireSession();
    const wallet = readDb().wallets[userId];
    return wallet ? { ...wallet, txns: [...wallet.txns] } : { userId, balance: 0, txns: [] };
  }
  return apiFetch("/wallet");
}

/**
 * Wallet top-up. The mock (and the API in simulated mode) credits the wallet at once.
 * With live card payments the API answers `pending` with a gateway `checkout`, and the
 * wallet is credited once the gateway confirms the payment.
 */
export type TopUpResult = { ok: boolean; amount: number; ref: string; balance: number; pending?: boolean; checkout?: GatewayCheckout };

export async function requestTopUp(amount: number, method = "Demo gateway"): Promise<TopUpResult> {
  if (!isLive("wallet")) {
    await delay(500);
    const { userId } = requireSession();
    if (!Number.isFinite(amount) || amount < TOPUP_MIN || amount > TOPUP_MAX) {
      throw new ApiError(400, `Top-ups must be between ${formatRs(TOPUP_MIN)} and ${formatRs(TOPUP_MAX)}.`);
    }
    return writeDb((db) => {
      const user = db.users.find((u) => u.id === userId);
      const ref = `TU-${db.counters.ref++}`;
      walletTxn(db, userId, { label: `Top-up · ${method}`, amount, type: "credit", kind: "topup", ref });
      addLedger(db, { ref, party: user?.name ?? "Wallet", amount, type: "topup" });
      notify(db, { userId }, "Wallet topped up", `${formatRs(amount)} added · ${ref}`, "/customer/wallet");
      logEvent(db, "ok", `Wallet top-up ${formatRs(amount)} settled for ${user?.name ?? userId} (${ref})`);
      return { ok: true, amount, ref, balance: walletFor(db, userId).balance };
    });
  }
  const res = await apiFetch<TopUpResult>("/wallet/topup", { method: "POST", body: JSON.stringify({ amount, method }) });
  if (res.checkout) return goToCheckout(res.checkout);
  return res;
}
