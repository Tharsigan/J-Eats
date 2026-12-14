import { readDb } from "../mock-db/db";
import { buildMockReceipt, ReceiptUnavailable, type Receipt, type ReceiptUnavailableCode } from "../receipt";
import { delay } from "../utils";
import { ApiError, apiFetch, isLive, requireSession } from "./client";

/**
 * One order's receipt, from the API's stored records (backend/receipts.py). Only the order's own
 * customer (or an admin) gets it; anyone else gets 404. Throws ReceiptUnavailable while there is no
 * receipt yet: a card payment the gateway hasn't confirmed, a failed payment, or nothing charged.
 */
export async function getOrderReceipt(orderId: string): Promise<Receipt> {
  if (!isLive("orders")) {
    await delay(150);
    const session = requireSession();
    const db = readDb();
    const order = db.orders.find((o) => o.id === orderId);
    // The same answer for someone else's order and a made-up one.
    if (!order || (session.role !== "admin" && order.customerId !== session.userId)) throw new ApiError(404, "Order not found.");
    const customer = db.users.find((u) => u.id === order.customerId);
    return buildMockReceipt(order, { name: customer?.name ?? order.customerName, email: customer?.email }, db.orders);
  }
  try {
    return await apiFetch<Receipt>(`/orders/${encodeURIComponent(orderId)}/receipt-data`);
  } catch (err) {
    if (err instanceof ApiError && err.status === 409 && err.code) {
      throw new ReceiptUnavailable(err.code as ReceiptUnavailableCode, err.message);
    }
    throw err;
  }
}
