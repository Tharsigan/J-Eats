import { readDb, writeDb, type MockDb } from "../mock-db/db";
import { addLedger, logEvent, notify, notifyVendor, walletFor, walletTxn } from "../mock-db/events";
import type { CourierJob, DeliveryProblemReason, Order } from "../types";
import { delay, formatRs, uid } from "../utils";
import { ApiError, apiFetch, isLive, requireSession } from "./client";
import { expireOffers, passOn, reservedForOther } from "../demo/dispatch";
import { loadDemoGeo } from "../demo/geo";
import { capacityOf, demoDeliveries, type RiderDeliveries } from "../demo/batching";

export type { ActiveDelivery, RiderDeliveries, RouteStop, DeliveryBatch } from "../demo/batching";

const ACTIVE_JOB: CourierJob["status"][] = ["accepted", "picked"];

function me(db: MockDb) {
  const { userId } = requireSession();
  const user = db.users.find((u) => u.id === userId);
  if (!user || user.role !== "courier") throw new ApiError(403, "Rider access only.");
  return user;
}

export type JobView = CourierJob & { order?: Order };

function withOrder(db: MockDb, job: CourierJob): JobView {
  return { ...job, order: db.orders.find((o) => o.id === job.orderId) };
}

/** Open jobs the rider has not declined, plus the rider's own jobs. */
export async function listJobs(): Promise<JobView[]> {
  if (!isLive("courier")) {
    await Promise.all([delay(120), loadDemoGeo()]);
    // Offers that ran out move to the next rider (the API does this in its background worker).
    const now = Date.now();
    if (readDb().jobs.some((j) => j.status === "open" && j.offerExpiresAt && new Date(j.offerExpiresAt).getTime() <= now)) {
      writeDb((d) => expireOffers(d, now));
    }
    const db = readDb();
    const rider = me(db);
    const online = db.riderOnline[rider.id] ?? true;
    return db.jobs
      .filter(
        (j) =>
          j.courierId === rider.id ||
          (online && j.status === "open" && !(j.declinedBy ?? []).includes(rider.id) && !reservedForOther(j, rider.id, now)),
      )
      .map((j) => withOrder(db, j))
      .sort((a, b) => (b.createdAt ?? "").localeCompare(a.createdAt ?? ""));
  }
  return apiFetch("/courier/jobs");
}

export async function getActiveJob(): Promise<JobView | null> {
  if (!isLive("courier")) {
    const db = readDb();
    const rider = me(db);
    const job = db.jobs.find((j) => j.courierId === rider.id && ACTIVE_JOB.includes(j.status));
    return job ? withOrder(db, job) : null;
  }
  return apiFetch("/courier/jobs/active");
}

/** Every live delivery I hold: count, capacity, batches and the recommended order of stops. */
export async function getDeliveries(): Promise<RiderDeliveries> {
  if (!isLive("courier")) {
    await Promise.all([delay(120), loadDemoGeo()]);
    const db = readDb();
    return demoDeliveries(db, me(db).id);
  }
  return apiFetch("/courier/deliveries");
}

export async function acceptJob(id: string): Promise<CourierJob | undefined> {
  if (!isLive("courier")) {
    await delay(250);
    return writeDb((db) => {
      const rider = me(db);
      if (!(db.riderOnline[rider.id] ?? true)) throw new ApiError(409, "Go online before accepting jobs.");
      const active = db.jobs.filter((j) => j.courierId === rider.id && ACTIVE_JOB.includes(j.status)).length;
      const cap = capacityOf(db.settings.maxActiveJobsPerRider);
      if (active >= cap) {
        throw new ApiError(
          409,
          cap === 1 ? "Finish your active delivery before accepting another job." : `You already have ${active} of ${cap} deliveries. Finish one before accepting another.`,
          "capacity_full",
        );
      }
      const job = db.jobs.find((j) => j.id === id);
      if (!job || job.status !== "open") throw new ApiError(409, "This job was already taken by another rider.");
      if (reservedForOther(job, rider.id)) throw new ApiError(409, "This job is being offered to another rider right now.");
      job.status = "accepted";
      job.courierId = rider.id;
      job.acceptedAt = new Date().toISOString();
      job.offeredTo = undefined;
      job.offerExpiresAt = undefined;
      const order = db.orders.find((o) => o.id === job.orderId);
      if (order) {
        order.courierId = rider.id;
        order.courierName = rider.name;
        if (order.customerId) {
          notify(db, { userId: order.customerId }, `Rider assigned · ${order.id}`, `${rider.name} is heading to ${job.from}.`, `/customer/track?id=${order.id}`);
        }
        notifyVendor(db, order.vendorId, `Rider for ${order.id}`, `${rider.name} accepted the delivery and is on the way.`, "/cafeteria/orders");
      }
      logEvent(db, "info", `Rider ${rider.name} accepted ${job.id}${job.orderId ? ` (${job.orderId})` : ""}`);
      return { ...job };
    });
  }
  return apiFetch(`/courier/jobs/${id}/accept`, { method: "POST" });
}

export async function declineJob(id: string): Promise<{ ok: boolean }> {
  if (!isLive("courier")) {
    await delay(120);
    return writeDb((db) => {
      const rider = me(db);
      const job = db.jobs.find((j) => j.id === id);
      if (!job) throw new ApiError(404, "Job not found.");
      job.declinedBy = [...new Set([...(job.declinedBy ?? []), rider.id])];
      if (job.offeredTo === rider.id) passOn(db, rider.id);
      logEvent(db, "info", `Rider ${rider.name} declined ${job.id}`);
      return { ok: true };
    });
  }
  return apiFetch(`/courier/jobs/${id}/decline`, { method: "POST" });
}

/**
 * Rider collected the food from the counter → order is out for delivery. With two or more bags from
 * the same counter, `pickupToken` (the counter number on the bag) must match this order.
 */
export async function pickUpJob(id: string, pickupToken?: string): Promise<CourierJob> {
  if (!isLive("courier")) {
    await delay(200);
    return writeDb((db) => {
      const rider = me(db);
      const job = db.jobs.find((j) => j.id === id && j.courierId === rider.id);
      if (!job || job.status !== "accepted") throw new ApiError(409, "Accept the job before picking it up.");
      const mine = db.orders.find((o) => o.id === job.orderId);
      if (mine?.pickupToken != null) {
        const sameCounter = db.jobs.filter(
          (j) => j.courierId === rider.id && j.status === "accepted" && db.orders.find((o) => o.id === j.orderId)?.vendorId === mine.vendorId,
        ).length;
        if (sameCounter > 1) {
          const given = (pickupToken ?? "").trim().replace(/^#/, "");
          if (!given) throw new ApiError(400, `You're collecting ${sameCounter} orders here. Enter the counter number on the bag for ${mine.id}.`, "pickup_token_required");
          if (given !== String(mine.pickupToken)) throw new ApiError(400, `That counter number isn't ${mine.id}'s. Check the bag and try again.`, "pickup_token_wrong");
        }
      }
      job.status = "picked";
      job.pickedAt = new Date().toISOString();
      const order = db.orders.find((o) => o.id === job.orderId);
      if (order) {
        const at = new Date().toISOString();
        order.status = "out_for_delivery";
        order.timeline = [...(order.timeline ?? []), { status: "out_for_delivery", at }];
        if (order.customerId) {
          notify(db, { userId: order.customerId }, `On the way · ${order.id}`, `${rider.name} collected your food from ${job.from}.`, `/customer/track?id=${order.id}`);
        }
      }
      logEvent(db, "info", `Order ${job.orderId} collected by ${rider.name}`);
      return { ...job };
    });
  }
  return apiFetch(`/courier/jobs/${id}/pickup`, { method: "POST", body: JSON.stringify(pickupToken ? { pickupToken } : {}) });
}

/** Drop-off confirmed with the customer's handover code → order delivered and the rider is paid the job payout. */
export async function completeJob(id: string, code = ""): Promise<CourierJob> {
  if (!isLive("courier")) {
    await delay(250);
    return writeDb((db) => {
      const rider = me(db);
      const job = db.jobs.find((j) => j.id === id && j.courierId === rider.id);
      if (!job || job.status !== "picked") throw new ApiError(409, "Pick up the order before marking it delivered.");
      const at = new Date().toISOString();
      job.status = "delivered";
      job.completedAt = at;
      (db.deliveryProblems ?? []).forEach((p) => {
        if (p.jobId === job.id && p.status === "open") Object.assign(p, { status: "resolved", resolvedAt: at, resolveNote: "Order delivered" });
      });
      const order = db.orders.find((o) => o.id === job.orderId);
      if (order) {
        order.status = "delivered";
        order.timeline = [...(order.timeline ?? []), { status: "delivered", at }];
        if (order.payment === "cash") order.paymentStatus = "paid";
        if (order.customerId) {
          notify(db, { userId: order.customerId }, `Delivered · ${order.id}`, "Enjoy your meal! Tap to rate your food.", "/customer/profile");
        }
        notifyVendor(db, order.vendorId, `Delivered · ${order.id}`, `${rider.name} completed the drop-off.`, "/cafeteria/orders");
      }
      if (job.cashFee) {
        // J Eats pays riders nothing: the customer pays the fee in cash at the door.
        notify(
          db,
          { userId: rider.id },
          "Collect your fee in cash",
          `${job.orderId}: the customer pays you ${formatRs(job.payout)} in cash. If they didn't, report it from the job within 24 hours.`,
          "/courier/jobs",
        );
        logEvent(db, "ok", `Order ${job.orderId} delivered by ${rider.name} · cash fee ${formatRs(job.payout)}`);
        return { ...job };
      }
      walletTxn(db, rider.id, {
        label: `Delivery payout · ${job.orderId ?? job.id}`,
        amount: job.payout,
        type: "credit",
        kind: "earning",
        ref: job.orderId,
      });
      addLedger(db, { ref: job.orderId ?? job.id, party: rider.name, amount: job.payout, type: "payout" });
      notify(db, { userId: rider.id }, "Payout credited", `${formatRs(job.payout)} for ${job.orderId ?? job.id}.`, "/courier/earnings");
      logEvent(db, "ok", `Order ${job.orderId} delivered by ${rider.name} · payout ${formatRs(job.payout)}`);
      return { ...job };
    });
  }
  return apiFetch(`/courier/jobs/${id}/complete`, { method: "POST", body: JSON.stringify({ code }) });
}

export async function getOnline(): Promise<boolean> {
  if (!isLive("courier")) {
    const db = readDb();
    return db.riderOnline[me(db).id] ?? true;
  }
  return apiFetch("/courier/status");
}

export async function setOnline(online: boolean): Promise<boolean> {
  if (!isLive("courier")) {
    return writeDb((db) => {
      const rider = me(db);
      db.riderOnline[rider.id] = online;
      if (!online) passOn(db, rider.id);
      logEvent(db, "info", `Rider ${rider.name} is ${online ? "online" : "offline"}`);
      return online;
    });
  }
  const out = await apiFetch<boolean>("/courier/status", { method: "POST", body: JSON.stringify({ online }) });
  // RiderPresence starts or stops sharing the waiting position with this (a tap counts as the go-ahead).
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("jeats:rider-online", { detail: online }));
  return out;
}

export type RiderStats = {
  today: number;
  todayCount: number;
  week: number;
  weekCount: number;
  balance: number;
  /** Payout already requested and waiting for an admin (live API only). */
  pendingPayout?: number;
  /** Average delivery stars from customers (live API only). */
  deliveryRating?: number;
  deliveryRatingCount?: number;
  history: JobView[];
};

export async function getRiderStats(): Promise<RiderStats> {
  if (!isLive("courier")) {
    await delay(80);
    const db = readDb();
    const rider = me(db);
    const startToday = new Date();
    startToday.setHours(0, 0, 0, 0);
    const startWeek = startToday.getTime() - 6 * 86_400_000;
    const done = db.jobs.filter((j) => j.courierId === rider.id && j.status === "delivered");
    const since = (t: number) => done.filter((j) => new Date(j.completedAt ?? 0).getTime() >= t);
    const today = since(startToday.getTime());
    const week = since(startWeek);
    return {
      today: today.reduce((n, j) => n + j.payout, 0),
      todayCount: today.length,
      week: week.reduce((n, j) => n + j.payout, 0),
      weekCount: week.length,
      balance: walletFor(db, rider.id).balance,
      history: db.jobs
        .filter((j) => j.courierId === rider.id || (j.declinedBy ?? []).includes(rider.id))
        .map((j) => withOrder(db, j))
        .sort((a, b) => (b.completedAt ?? b.createdAt ?? "").localeCompare(a.completedAt ?? a.createdAt ?? "")),
    };
  }
  return apiFetch("/courier/stats");
}

/**
 * Withdraw the rider wallet to the bank. The mock pays out at once; the live API
 * records a payout request (`status: "pending"`) that an admin approves.
 */
export type WithdrawResult = { amount: number; id?: string; status?: "pending" };

export async function withdrawEarnings(): Promise<WithdrawResult> {
  if (!isLive("courier")) {
    await delay(350);
    return writeDb((db) => {
      const rider = me(db);
      const wallet = walletFor(db, rider.id);
      if (wallet.balance <= 0) throw new ApiError(400, "No earnings available to withdraw.");
      const amount = wallet.balance;
      walletTxn(db, rider.id, { label: "Withdrawal · simulated bank transfer", amount, type: "debit", kind: "withdrawal" });
      logEvent(db, "ok", `Rider ${rider.name} withdrew ${formatRs(amount)} (simulated)`);
      return { amount };
    });
  }
  return apiFetch("/courier/withdraw", { method: "POST" });
}

/** The customer didn't pay this delivery's cash fee: ask a J Eats admin to take it from their wallet (within 24 hours). */
export async function reportUnpaidFee(id: string, note = ""): Promise<CourierJob> {
  if (!isLive("courier")) {
    await delay(200);
    return writeDb((db) => {
      const rider = me(db);
      const job = db.jobs.find((j) => j.id === id && j.courierId === rider.id);
      if (!job || job.status !== "delivered") throw new ApiError(409, "You can report an unpaid fee only for a job you delivered.");
      if (!job.cashFee) throw new ApiError(409, "This delivery has no cash fee to report.");
      if (job.feeClaim) throw new ApiError(409, "You have already reported this delivery.");
      job.feeClaim = "open";
      notify(db, { role: "admin" }, "Rider fee not paid", `${rider.name} says the customer of ${job.orderId} didn't pay the ${formatRs(job.payout)} cash fee.${note ? ` ${note}` : ""}`, "/admin/rider-fees");
      return { ...job };
    });
  }
  return apiFetch(`/courier/jobs/${id}/fee-claim`, { method: "POST", body: JSON.stringify({ note }) });
}

export const PROBLEM_REASONS: Record<DeliveryProblemReason, string> = {
  no_answer: "the customer isn't answering",
  address: "the address is wrong or can't be reached",
  refused: "the customer refused the order",
  other: "another problem",
};

/** I can't complete this delivery. Moves no money: a J Eats admin tells me to retry or cancels the order. */
export async function reportDeliveryProblem(id: string, reason: DeliveryProblemReason, note = ""): Promise<CourierJob> {
  if (!isLive("courier")) {
    await delay(200);
    return writeDb((db) => {
      const rider = me(db);
      const text = note.trim().replace(/\s+/g, " ").slice(0, 200);
      if (!(reason in PROBLEM_REASONS)) throw new ApiError(400, "Choose what went wrong: no answer, address, refused or other.");
      if (reason === "other" && !text) throw new ApiError(400, "Say briefly what went wrong.");
      const job = db.jobs.find((j) => j.id === id && j.courierId === rider.id);
      const order = job ? db.orders.find((o) => o.id === job.orderId) : undefined;
      if (!job || job.status !== "picked" || !order) throw new ApiError(409, "You can report a problem only for a delivery you have picked up.");
      const problems = (db.deliveryProblems ??= []);
      if (problems.some((p) => p.jobId === id && p.status === "open")) {
        throw new ApiError(409, "You have already reported this delivery. A J Eats admin will get back to you.");
      }
      problems.unshift({
        id: uid("dp"), orderId: order.id, jobId: id, courierId: rider.id, courierName: rider.name, reason,
        note: text || null, status: "open", createdAt: new Date().toISOString(),
      });
      job.problem = { reason, note: text || null, status: "open", answer: null };
      const what = PROBLEM_REASONS[reason];
      notify(db, { role: "admin" }, `Delivery problem · ${order.id}`, `${rider.name} reports ${what}${text ? `: ${text}` : ""}. Tell the rider to retry, or cancel the order.`, "/admin/delivery-problems");
      if (order.customerId) {
        notify(db, { userId: order.customerId }, `Your rider needs you · ${order.id}`, `${rider.name} can't complete your delivery: ${what}. Please be at ${order.destination} and keep your phone on.`, `/customer/track?id=${order.id}`);
      }
      logEvent(db, "warn", `Rider ${rider.name} reported a delivery problem on ${order.id}: ${reason}`);
      return { ...job };
    });
  }
  return apiFetch(`/courier/jobs/${id}/problem`, { method: "POST", body: JSON.stringify({ reason, note }) });
}

/**
 * My position while I'm online and waiting for jobs (live mode only), so the nearest rider is
 * offered new deliveries first. Only the latest position is kept, and only to choose riders.
 */
export async function sendPresence(fix: { lat: number; lng: number; accuracy: number; t?: number }): Promise<{ used: boolean; reason?: string }> {
  if (!isLive("courier")) return { used: false, reason: "demo" };
  return apiFetch("/courier/presence", { method: "POST", body: JSON.stringify(fix) });
}

export async function clearPresence(): Promise<{ ok: boolean }> {
  if (!isLive("courier")) return { ok: true };
  return apiFetch("/courier/presence", { method: "DELETE" });
}
