import { readDb, resetDb, writeDb, type MockDb } from "../mock-db/db";
import { logEvent, notify, notifyVendor } from "../mock-db/events";
import { demoCandidates, dispatchCfg, expireOffers } from "../demo/dispatch";
import { loadDemoGeo } from "../demo/geo";
import type {
  CourierJob,
  CustomerSubRole,
  DeliveryProblem,
  LedgerEntry,
  Order,
  PlatformSettings,
  PricingChange,
  Role,
  SystemLog,
  User,
  VerificationApplication,
  VerificationStatus,
} from "../types";
import { RIDER_FEE_CATEGORY, RIDER_FEES, rateProblem, riderFeeQuote, type RateTable } from "../riderFee";
import { delay, formatRs, uid } from "../utils";
import { ApiError, apiFetch, apiFetchBlob, currentSession, isLive } from "./client";
import { hourBuckets, rangeStart, type StatsRange } from "./cafeteria";
import { cancelNote, releaseOrder } from "./orders";

export type { SystemLog };

export async function getLedger(type?: LedgerEntry["type"] | "all"): Promise<LedgerEntry[]> {
  if (!isLive("admin")) {
    await delay(120);
    const ledger = readDb().ledger;
    return ledger.filter((l) => !type || type === "all" || l.type === type);
  }
  return apiFetch(`/admin/ledger${type && type !== "all" ? `?type=${type}` : ""}`);
}

export async function getPeakHours(range: StatsRange = "week"): Promise<{ hour: string; value: number }[]> {
  if (!isLive("admin")) {
    await delay(80);
    const from = rangeStart(range);
    return hourBuckets(readDb().orders.filter((o) => new Date(o.createdAt ?? 0).getTime() >= from));
  }
  return apiFetch(`/admin/analytics/peak?range=${range}`);
}

export async function getLogs(): Promise<SystemLog[]> {
  if (!isLive("admin")) {
    await delay(80);
    return [...readDb().logs];
  }
  return apiFetch<SystemLog[]>("/admin/logs");
}

export async function listPendingApprovals(): Promise<VerificationApplication[]> {
  if (!isLive("approvals")) {
    await delay(100);
    return [...readDb().applications].sort((a, b) => {
      const pa = a.verificationStatus === "pending" ? 0 : 1;
      const pb = b.verificationStatus === "pending" ? 0 : 1;
      return pa - pb || b.submittedAt.localeCompare(a.submittedAt);
    });
  }
  return apiFetch<VerificationApplication[]>("/admin/approvals");
}

/** Mock database: approve or reject one application (same rules as the Flask API). */
function mockDecide(
  db: MockDb,
  id: string,
  status: Exclude<VerificationStatus, "pending">,
  via = "",
): VerificationApplication {
  const application = db.applications.find((item) => item.id === id);
  if (!application) throw new ApiError(404, "Application not found.");
  if (application.verificationStatus !== "pending") {
    throw new ApiError(409, `This application was already ${application.verificationStatus}.`);
  }
  if (status === "approved" && application.emailVerified === false) throw new ApiError(409, NOT_VERIFIED);
  application.verificationStatus = status;
  let user = db.users.find((item) => item.id === application.userId);
  if (!user && status === "approved") {
    user = {
      id: application.userId,
      name: application.name,
      email: application.email,
      role: application.role,
      campusId: application.idNumber || application.userId,
      customerSubRole: application.customerSubRole,
      faculty: application.faculty,
      idNumber: application.idNumber,
      verificationDocName: application.documents[0]?.name,
      verificationDocUrl: application.documents[0]?.url,
      status: "active",
    };
    db.users.push(user);
  }
  if (user) {
    user.verificationStatus = status;
    if (status === "approved") {
      if (user.role === "customer" && !db.wallets[user.id]) db.wallets[user.id] = { userId: user.id, balance: 0, txns: [] };
      if (user.role === "courier") {
        if (!db.wallets[user.id]) db.wallets[user.id] = { userId: user.id, balance: 0, txns: [] };
        db.riderOnline[user.id] = true;
      }
      // An approved cafeteria gets its own vendor listing (closed until it adds a menu).
      if (user.role === "cafeteria" && !user.vendorId) {
        const vendorId = uid("v");
        db.vendors.push({
          id: vendorId,
          name: application.name,
          location: application.extra?.replace(/^Owner:.*$/, "") || "University campus",
          distanceKm: 0.5,
          openNow: true,
          opensAt: "6:00 AM",
          closesAt: "8:00 PM",
        });
        db.queues[vendorId] = 0;
        user.vendorId = vendorId;
      }
    }
    notify(
      db,
      { userId: user.id },
      status === "approved" ? "Account approved" : "Verification rejected",
      status === "approved" ? "Welcome to J Eats! You can now sign in." : "Your documents could not be verified.",
    );
  }
  logEvent(
    db,
    status === "approved" ? "ok" : "warn",
    `Admin ${status} ${application.role === "courier" ? "rider" : application.role} application: ${application.name}${via}`,
  );
  return { ...application };
}

const NOT_VERIFIED =
  "This applicant has not confirmed their email yet. Resend the confirmation email, then approve once they confirm.";

export async function reviewApplication(
  id: string,
  status: Exclude<VerificationStatus, "pending">,
): Promise<VerificationApplication> {
  if (!isLive("approvals")) {
    await delay(250);
    return writeDb((db) => mockDecide(db, id, status));
  }
  return apiFetch<VerificationApplication>(`/admin/approvals/${id}`, {
    method: "POST",
    body: JSON.stringify({ status }),
  });
}

export type BulkApproveResult = {
  approved: VerificationApplication[];
  skipped: { id: string; name?: string; reason: string }[];
};

/** Approve many applications. Only pending ones with a confirmed email are approved; the rest come back in `skipped`. */
export async function bulkApproveApplications(ids: string[]): Promise<BulkApproveResult> {
  if (!isLive("approvals")) {
    await delay(300);
    return writeDb((db) => {
      const result: BulkApproveResult = { approved: [], skipped: [] };
      const unique = [...new Set(ids)];
      for (const id of unique) {
        try {
          result.approved.push(mockDecide(db, id, "approved", " (bulk)"));
        } catch (err) {
          const name = db.applications.find((a) => a.id === id)?.name;
          result.skipped.push({ id, name, reason: err instanceof Error ? err.message : "Could not approve." });
        }
      }
      if (result.approved.length) {
        logEvent(db, "ok", `Admin bulk-approved ${result.approved.length} of ${unique.length} applications: ${result.approved.map((a) => a.name).join(", ")}`);
      }
      return result;
    });
  }
  return apiFetch<BulkApproveResult>("/admin/approvals/bulk", { method: "POST", body: JSON.stringify({ ids }) });
}

/** Send a new confirmation email to an applicant who hasn't confirmed their address yet. */
export async function resendApplicantVerification(id: string): Promise<{ ok: boolean; email: string }> {
  if (!isLive("approvals")) {
    await delay(150);
    const application = readDb().applications.find((a) => a.id === id);
    if (!application) throw new ApiError(404, "Application not found.");
    if (application.emailVerified !== false) throw new ApiError(409, "This applicant has already confirmed their email.");
    return { ok: true, email: application.email };
  }
  return apiFetch(`/admin/approvals/${id}/resend-verification`, { method: "POST" });
}

/**
 * Verification documents stored by Flask are only served to signed-in admins, so
 * they are fetched with the admin's token instead of being opened as plain links.
 * Returns true for document URLs that need this (paths on the API like /admin/documents/12).
 */
export function isProtectedDocument(url: string) {
  return isLive("approvals") && url.startsWith("/admin/documents/");
}

export async function fetchVerificationDocument(url: string): Promise<Blob> {
  if (!isProtectedDocument(url)) throw new ApiError(400, "This document is not stored on the server.");
  return apiFetchBlob(url);
}

export async function listUsers(): Promise<User[]> {
  if (!isLive("users")) {
    await delay(100);
    return readDb().users.map(({ password: _p, ...u }) => {
      void _p;
      return u;
    });
  }
  return apiFetch("/admin/users");
}

export async function setUserStatus(id: string, status: "active" | "suspended"): Promise<User> {
  if (!isLive("users")) {
    await delay(150);
    return writeDb((db) => {
      const user = db.users.find((u) => u.id === id);
      if (!user) throw new ApiError(404, "User not found.");
      if (user.role === "admin") throw new ApiError(403, "Administrator accounts cannot be suspended here.");
      user.status = status;
      logEvent(db, status === "suspended" ? "warn" : "ok", `Admin ${status === "suspended" ? "suspended" : "reactivated"} ${user.name} (${user.role})`);
      return { ...user };
    });
  }
  return apiFetch(`/admin/users/${id}/status`, { method: "POST", body: JSON.stringify({ status }) });
}

export async function listAllOrders(): Promise<Order[]> {
  if (!isLive("admin")) {
    await delay(100);
    return [...readDb().orders].sort((a, b) => (b.createdAt ?? "").localeCompare(a.createdAt ?? ""));
  }
  return apiFetch("/admin/orders");
}

export type PlatformStats = {
  customers: { total: number; student: number; academic: number; nonAcademic: number };
  riders: { approved: number; pending: number; online: number };
  cafeterias: { approved: number; pending: number };
  orders: { total: number; completed: number; active: number; cancelled: number };
  volume: number;
  activeDeliveries: number;
  /** Ready to review (email confirmed), by role; awaitingEmail = pending applicants who haven't confirmed yet. */
  pendingApplications: { courier: number; cafeteria: number; customer: number; awaitingEmail?: number };
  byHour: { hour: string; value: number }[];
  byVendor: { name: string; revenue: number; orders: number }[];
  byStatus: { status: string; count: number }[];
};

export async function getPlatformStats(range: StatsRange = "today"): Promise<PlatformStats> {
  if (!isLive("admin")) {
    await delay(100);
    const db = readDb();
    const from = rangeStart(range);
    const orders = db.orders.filter((o) => new Date(o.createdAt ?? 0).getTime() >= from);
    const count = (role: Role, status?: VerificationStatus) =>
      db.users.filter((u) => u.role === role && (!status || (u.verificationStatus ?? "approved") === status)).length;
    const approvedCustomers = db.users.filter((u) => u.role === "customer" && (u.verificationStatus ?? "approved") === "approved");
    const pending = db.applications.filter((a) => a.verificationStatus === "pending");
    const live = ["placed", "accepted", "preparing", "ready", "out_for_delivery"];
    const byVendor = db.vendors
      .map((v) => {
        const vo = orders.filter((o) => o.vendorId === v.id && o.status !== "cancelled");
        return { name: v.name, revenue: vo.reduce((n, o) => n + o.total, 0), orders: vo.length };
      })
      .sort((a, b) => b.revenue - a.revenue);
    const statuses = ["placed", "accepted", "preparing", "ready", "out_for_delivery", "delivered", "cancelled"];
    return {
      customers: {
        total: approvedCustomers.length,
        student: approvedCustomers.filter((u) => u.customerSubRole === "student").length,
        academic: approvedCustomers.filter((u) => u.customerSubRole === "academic").length,
        nonAcademic: approvedCustomers.filter((u) => u.customerSubRole === "non-academic").length,
      },
      riders: {
        approved: count("courier", "approved"),
        pending: count("courier", "pending"),
        online: db.users.filter((u) => u.role === "courier" && u.verificationStatus === "approved" && (db.riderOnline[u.id] ?? true)).length,
      },
      cafeterias: { approved: count("cafeteria", "approved"), pending: count("cafeteria", "pending") },
      orders: {
        total: orders.length,
        completed: orders.filter((o) => o.status === "delivered").length,
        active: db.orders.filter((o) => live.includes(o.status)).length,
        cancelled: orders.filter((o) => o.status === "cancelled").length,
      },
      volume: orders.filter((o) => o.status !== "cancelled").reduce((n, o) => n + o.total, 0),
      activeDeliveries: db.jobs.filter((j) => j.status === "accepted" || j.status === "picked").length,
      pendingApplications: {
        courier: pending.filter((a) => a.role === "courier").length,
        cafeteria: pending.filter((a) => a.role === "cafeteria").length,
        customer: pending.filter((a) => a.role === "customer").length,
      },
      byHour: hourBuckets(orders),
      byVendor,
      byStatus: statuses.map((status) => ({ status, count: orders.filter((o) => o.status === status).length })),
    };
  }
  return apiFetch(`/admin/stats?range=${range}`);
}

/** The demo's live rates (starting rates until an admin changes them). */
export function mockFeeRates(db: MockDb): RateTable {
  return { ...RIDER_FEES, ...(db.feeRates ?? {}) };
}

function settingsOut(db: MockDb, userId?: string): PlatformSettings {
  const user = userId ? db.users.find((u) => u.id === userId) : undefined;
  const weatherMode = db.settings.weatherMode ?? "normal";
  const table = mockFeeRates(db);
  const mine = user?.role === "customer" ? riderFeeQuote(user.customerSubRole, weatherMode, table) : undefined;
  return {
    ...db.settings,
    weatherMode,
    riderFees: (Object.keys(table) as CustomerSubRole[]).map((category) => ({ category, label: RIDER_FEE_CATEGORY[category], ...table[category] })),
    ...(mine ? { myRiderFee: mine.final, myRiderFeeParts: mine } : {}),
  };
}

export async function getSettings(): Promise<PlatformSettings> {
  if (!isLive("admin")) {
    return settingsOut(readDb(), currentSession()?.userId);
  }
  return apiFetch("/admin/settings");
}

export async function saveSettings(next: PlatformSettings): Promise<PlatformSettings> {
  if (!isLive("admin")) {
    await delay(200);
    if (next.deliveryFee < 0 || next.riderPayout < 0) throw new ApiError(400, "Fees cannot be negative.");
    if (next.cashCutoffHour < 0 || next.cashCutoffHour > 23) throw new ApiError(400, "Cash cutoff must be an hour between 0 and 23.");
    for (const r of next.riderFees ?? []) {
      const problem = rateProblem(r.normal, r.rainy);
      if (problem) throw new ApiError(400, `${RIDER_FEE_CATEGORY[r.category] ?? r.category}: ${problem}`);
    }
    const session = currentSession();
    return writeDb((db) => {
      const before = db.settings;
      const admin = db.users.find((u) => u.id === session?.userId);
      const adminName = admin?.name ?? "Admin";
      const { riderFees, myRiderFee: _mine, myRiderFeeParts: _parts, ...kept } = next;
      void _mine;
      void _parts;
      db.settings = { ...kept, maxActiveJobsPerRider: Math.max(1, Math.round(next.maxActiveJobsPerRider)) };
      db.menu.forEach((m) => (m.deliveryFrom = db.settings.deliveryFee));
      const history = (db.pricingChanges ??= []);
      const record = (c: Omit<PricingChange, "id" | "changedAt" | "changedBy" | "adminName">) =>
        history.unshift({ id: uid("pc"), changedAt: new Date().toISOString(), changedBy: admin?.id ?? null, adminName, ...c });
      const wasWeather = before.weatherMode ?? "normal";
      const nowWeather = db.settings.weatherMode ?? "normal";
      if (wasWeather !== nowWeather) {
        record({ field: "weather_mode", oldValue: wasWeather, newValue: nowWeather });
        logEvent(db, "ok", `${adminName} switched delivery fees to ${nowWeather} rates`);
      }
      if (riderFees) {
        const table = mockFeeRates(db);
        const changed: string[] = [];
        for (const r of riderFees) {
          const old = table[r.category];
          if (!old) continue;
          for (const column of ["normal", "rainy"] as const) {
            if (old[column] !== r[column]) {
              record({ field: "rate", category: r.category, column, oldValue: old[column].toFixed(2), newValue: r[column].toFixed(2) });
              changed.push(`${RIDER_FEE_CATEGORY[r.category]} ${column} ${formatRs(old[column])} → ${formatRs(r[column])}`);
            }
          }
          table[r.category] = { normal: r.normal, rainy: r.rainy };
        }
        db.feeRates = table;
        if (changed.length) logEvent(db, "ok", `${adminName} changed delivery fees: ${changed.join("; ")}`);
      }
      if (before.orderingOpen !== db.settings.orderingOpen) {
        notify(
          db,
          { role: "customer" },
          db.settings.orderingOpen ? "Ordering is open" : "Ordering paused",
          db.settings.orderingOpen ? "Campus kitchens are taking orders again." : "New orders are paused by campus operations.",
        );
      }
      logEvent(
        db,
        "ok",
        `Settings saved · delivery ${formatRs(db.settings.deliveryFee)} · rider payout ${formatRs(db.settings.riderPayout)} · cash until ${db.settings.cashCutoffHour}:00 · ordering ${db.settings.orderingOpen ? "open" : "paused"}`,
      );
      return settingsOut(db, session?.userId);
    });
  }
  return apiFetch("/admin/settings", { method: "PUT", body: JSON.stringify(next) });
}

/** Every change to the delivery fee rates and the rain switch, newest first. */
export async function getPricingChanges(): Promise<PricingChange[]> {
  if (!isLive("admin")) {
    await delay(100);
    return [...(readDb().pricingChanges ?? [])];
  }
  return apiFetch("/admin/pricing-changes");
}

/** Riders' delivery-problem reports (open first). */
export async function getDeliveryProblems(status: "open" | "all" = "open"): Promise<DeliveryProblem[]> {
  if (!isLive("admin")) {
    await delay(100);
    const db = readDb();
    const rows = (db.deliveryProblems ?? []).filter((p) => status === "all" || p.status === "open");
    return rows.map((p) => {
      const o = db.orders.find((x) => x.id === p.orderId);
      return { ...p, customerName: o?.customerName ?? null, destination: o?.destination ?? null, orderStatus: o?.status ?? null };
    });
  }
  return apiFetch(`/admin/delivery-problems?status=${status}`);
}

/** Cancel any active order (J Eats support). `fault` decides the split, as for every cancel: customer
 * (the cafeteria keeps 50% of the food after accepting; the rider is paid from the customer's wallet),
 * cafeteria (full refund; the cafeteria pays the rider) or system (full refund). */
export async function adminCancelOrder(id: string, reason: string, fault: "customer" | "cafeteria" | "system"): Promise<Order> {
  if (!isLive("admin")) {
    await delay(200);
    return writeDb((db) => {
      const order = db.orders.find((o) => o.id === id);
      if (!order) throw new ApiError(404, "Order not found.");
      if (!reason.trim()) throw new ApiError(400, "Give a reason for cancelling the order.");
      if (["delivered", "cancelled"].includes(order.status)) throw new ApiError(409, "Only active orders can be cancelled.");
      releaseOrder(db, order, reason.trim(), "J Eats support", fault);
      if (order.customerId) {
        notify(db, { userId: order.customerId }, `Order ${id} cancelled`,
               `J Eats support cancelled it: ${reason.trim()}. ${cancelNote(order)}`, `/customer/track?id=${id}`);
      }
      logEvent(db, "warn", `Admin cancelled ${id}: ${reason.trim()}`);
      return { ...order };
    });
  }
  return apiFetch(`/admin/orders/${id}/cancel`, { method: "POST", body: JSON.stringify({ reason, fault }) });
}

/** Tell the rider to try again. Moves no money. To give up, cancel the order instead. */
export async function retryDelivery(problemId: string, note: string): Promise<DeliveryProblem> {
  if (!isLive("admin")) {
    await delay(150);
    return writeDb((db) => {
      const p = (db.deliveryProblems ?? []).find((x) => x.id === problemId);
      if (!p) throw new ApiError(404, "Report not found.");
      if (p.status !== "open") throw new ApiError(409, "This report is already answered.");
      const text = note.trim().replace(/\s+/g, " ").slice(0, 200);
      if (!text) throw new ApiError(400, "Tell the rider what to do, for example \"Customer is coming down, wait 5 minutes\".");
      p.status = "resolved";
      p.resolvedAt = new Date().toISOString();
      p.resolveNote = text;
      const job = db.jobs.find((j) => j.id === p.jobId);
      if (job) job.problem = { reason: p.reason, note: p.note, status: "resolved", answer: text };
      notify(db, { userId: p.courierId }, `Try again · ${p.orderId}`, `J Eats support: ${text}`, "/courier/navigate");
      logEvent(db, "ok", `Admin told the rider to retry ${p.orderId}: ${text}`);
      return { ...p };
    });
  }
  return apiFetch(`/admin/delivery-problems/${problemId}/retry`, { method: "POST", body: JSON.stringify({ note }) });
}

export async function resetDemoData(): Promise<{ ok: boolean }> {
  if (!isLive("admin")) {
    await delay(200);
    resetDb();
    return { ok: true };
  }
  return apiFetch("/admin/reset", { method: "POST" });
}

/** A rider J Eats could give an open delivery job to (automatic assignment, live mode only). */
export type DispatchCandidate = {
  courierId: string;
  name: string;
  activeJobs: number;
  /** Metres to the canteen from the rider's latest shared location (null: no fresh location). */
  distanceM: number | null;
  alongPaths: boolean;
  locationAt: string | null;
  /** True when the rider could get an automatic offer right now. */
  eligible: boolean;
  reason: string | null;
};

export async function listDispatchCandidates(jobId: string): Promise<DispatchCandidate[]> {
  if (!isLive("admin")) {
    await Promise.all([delay(100), loadDemoGeo()]);
    const db = readDb();
    const job = db.jobs.find((j) => j.id === jobId);
    if (!job) throw new ApiError(404, "Job not found.");
    // Manual assignment isn't an automatic offer, so earlier offers don't rule a rider out.
    return demoCandidates(db, job, undefined, Date.now(), false);
  }
  return apiFetch(`/admin/jobs/${jobId}/candidates`);
}

export type DispatchSettings = {
  autoDispatch: boolean;
  /** How long one rider has to answer an offer. */
  offerSeconds: number;
  /** Riders asked in turn before the job goes to the open board. */
  maxOffers: number;
  /** A rider's location counts only if it is newer than this. */
  presenceFreshSeconds: number;
  /** Riders farther than this from the canteen aren't offered the job. */
  radiusM: number;
};

export type DispatchJob = CourierJob & { offeredToName?: string; courierName?: string };

/** Automatic rider assignment: its settings and the jobs waiting for a rider or being offered now. */
export async function getDispatch(): Promise<{ settings: DispatchSettings; jobs: DispatchJob[] }> {
  if (!isLive("admin")) {
    await Promise.all([delay(80), loadDemoGeo()]);
    const now = Date.now();
    if (readDb().jobs.some((j) => j.status === "open" && j.offerExpiresAt && new Date(j.offerExpiresAt).getTime() <= now)) {
      writeDb((d) => expireOffers(d, now));
    }
    const db = readDb();
    const cfg = dispatchCfg(db);
    const name = (id?: string) => db.users.find((u) => u.id === id)?.name;
    return {
      settings: { autoDispatch: cfg.enabled, offerSeconds: cfg.offerSeconds, maxOffers: cfg.maxOffers, presenceFreshSeconds: cfg.presenceFreshSeconds, radiusM: cfg.radiusM },
      jobs: db.jobs
        .filter((j) => j.status === "open" || j.status === "accepted")
        .map((j) => ({ ...j, offeredToName: name(j.offeredTo), courierName: name(j.courierId) })),
    };
  }
  return apiFetch("/admin/dispatch");
}

/** Same limits as the API (routes/dispatch_admin.py LIMITS). */
export const DISPATCH_LIMITS: Record<Exclude<keyof DispatchSettings, "autoDispatch">, [number, number]> = {
  offerSeconds: [15, 600],
  maxOffers: [1, 20],
  presenceFreshSeconds: [30, 1800],
  radiusM: [100, 20000],
};

export async function saveDispatchSettings(s: DispatchSettings): Promise<DispatchSettings> {
  if (!isLive("admin")) {
    await delay(150);
    for (const [k, [lo, hi]] of Object.entries(DISPATCH_LIMITS)) {
      const v = s[k as keyof typeof DISPATCH_LIMITS];
      if (!Number.isInteger(v) || v < lo || v > hi) throw new ApiError(400, `${k} must be between ${lo} and ${hi}.`);
    }
    return writeDb((db) => {
      db.dispatch = { enabled: s.autoDispatch, offerSeconds: s.offerSeconds, maxOffers: s.maxOffers, radiusM: s.radiusM, presenceFreshSeconds: s.presenceFreshSeconds };
      logEvent(db, "info", "Admin changed rider assignment settings");
      return { ...s };
    });
  }
  return apiFetch("/admin/dispatch/settings", { method: "PUT", body: JSON.stringify(s) });
}

/** Give an open delivery job straight to a rider (fallback when nobody takes it). */
export async function assignJob(jobId: string, courierId: string): Promise<CourierJob> {
  if (!isLive("admin")) {
    await delay(200);
    return writeDb((db) => {
      const job = db.jobs.find((j) => j.id === jobId);
      if (!job || job.status !== "open") throw new ApiError(409, "This job already has a rider.");
      const rider = db.users.find((u) => u.id === courierId && u.role === "courier" && u.verificationStatus === "approved");
      if (!rider) throw new ApiError(404, "Rider not found.");
      if (!(db.riderOnline[rider.id] ?? true)) throw new ApiError(409, `${rider.name} is offline.`);
      if (db.jobs.some((j) => j.courierId === rider.id && (j.status === "accepted" || j.status === "picked"))) {
        throw new ApiError(409, `${rider.name} is already on a delivery.`);
      }
      const at = new Date().toISOString();
      Object.assign(job, { status: "accepted", courierId: rider.id, acceptedAt: at, offeredTo: undefined, offerExpiresAt: undefined });
      const order = db.orders.find((o) => o.id === job.orderId);
      if (order) {
        order.courierId = rider.id;
        order.courierName = rider.name;
        if (order.customerId) notify(db, { userId: order.customerId }, `Rider assigned · ${order.id}`, `${rider.name} is heading to ${job.from}.`, `/customer/track?id=${order.id}`);
        notifyVendor(db, order.vendorId, `Rider for ${order.id}`, `J Eats assigned ${rider.name} to this delivery.`, "/cafeteria/orders");
      }
      notify(db, { userId: rider.id }, "Delivery assigned to you", `${job.from} → ${job.to}. J Eats support assigned it to you.`, "/courier/jobs");
      logEvent(db, "info", `Admin assigned ${job.id} to ${rider.name}`);
      return { ...job };
    });
  }
  return apiFetch(`/admin/jobs/${jobId}/assign`, { method: "POST", body: JSON.stringify({ courierId }) });
}
