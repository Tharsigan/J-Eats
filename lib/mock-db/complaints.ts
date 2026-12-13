/**
 * Customer complaints in the browser demo (mock mode). Same rules and the same shapes as the
 * Flask API (backend/complaints.py), kept in the demo's own storage (lib/mock-db/db.ts). Nothing
 * here ever reaches the real API, and the real API never reads it.
 */
import type { Complaint, ComplaintCategory, ComplaintEvent, ComplaintFault, ComplaintStatus } from "../api/complaints";
import { ApiError, requireSession } from "../api/client";
import type { Order } from "../types";
import { formatRs, uid } from "../utils";
import { readDb, writeDb, type DbUser, type MockDb } from "./db";
import { addLedger, logEvent, notify, notifyVendor, walletTxn } from "./events";

export type DemoComplaint = {
  id: string;
  orderId: string;
  customerId: string;
  vendorId?: string;
  courierId?: string;
  category: ComplaintCategory;
  description: string;
  status: ComplaintStatus;
  requestedAmount?: number;
  fault?: ComplaintFault;
  response?: string;
  refundAmount?: number;
  refundId?: string;
  createdAt: string;
  updatedAt: string;
  resolvedAt?: string;
  events: ComplaintEvent[];
  /** Photos as data URLs (small, so the demo's local storage holds them). */
  evidence: { id: number; name: string; at: string; dataUrl: string }[];
};

export const LABELS: Record<ComplaintCategory, string> = {
  missing_item: "Missing item",
  wrong_item: "Wrong item",
  food_quality: "Food quality",
  late_delivery: "Late delivery",
  rider_conduct: "Rider conduct",
  refund_issue: "Refund problem",
  payment_issue: "Payment problem",
  other: "Other",
};
const OPEN: ComplaintStatus[] = ["open", "investigating"];
const FAULTS: ComplaintFault[] = ["cafeteria", "rider", "customer", "none"];
const MAX_EVIDENCE = 3;
/** Local storage is small, so demo photos are capped lower than the API's. */
export const DEMO_EVIDENCE_BYTES = 300_000;

const store = (db: MockDb) => (db.complaints ??= []);
const now = () => new Date().toISOString();

function me(db: MockDb, roles: string[]): DbUser {
  const { userId } = requireSession();
  const user = db.users.find((u) => u.id === userId);
  if (!user || !roles.includes(user.role)) throw new ApiError(403, "You can't open complaints from this account.");
  return user;
}

function mine(db: MockDb, id: string, user: DbUser) {
  const c = store(db).find((x) => x.id === id);
  if (!c || (user.role !== "admin" && c.customerId !== user.id)) throw new ApiError(404, "Complaint not found.");
  return c;
}

function event(c: DemoComplaint, by: string, kind: ComplaintEvent["kind"], extra: Partial<ComplaintEvent> = {}) {
  c.events.push({ kind, by, at: now(), ...extra });
  c.updatedAt = now();
}

/** What the food cost, the most a complaint can ever give back (the rider's fee is never in it). */
const foodTotal = (o: Order) => Math.max(0, o.total);

/** The most a complaint may still refund on this order, the same rule as the API. */
export function refundable(o: Order): number {
  if (o.status !== "delivered" || !["paid", "part_refunded"].includes(o.paymentStatus ?? "paid")) return 0;
  if ((o.refunds ?? []).some((r) => r.kind === "complaint" && r.status !== "failed")) return 0;
  const done = (o.refunds ?? []).filter((r) => r.status !== "failed").reduce((n, r) => n + r.amount, 0);
  return Math.max(0, Math.round((foodTotal(o) - done) * 100) / 100);
}

function view(db: MockDb, c: DemoComplaint, opts: { detail?: boolean; admin?: boolean } = {}): Complaint {
  const order = db.orders.find((o) => o.id === c.orderId);
  const out: Complaint = {
    id: c.id,
    orderId: c.orderId,
    category: c.category,
    categoryLabel: LABELS[c.category],
    description: c.description,
    status: c.status,
    requestedAmount: c.requestedAmount,
    fault: c.fault,
    response: c.response,
    refundAmount: c.refundAmount,
    refundId: c.refundId,
    createdAt: c.createdAt,
    updatedAt: c.updatedAt,
    resolvedAt: c.resolvedAt,
    vendorName: order?.vendorName,
  };
  if (opts.admin) {
    out.customerId = c.customerId;
    out.customerName = order?.customerName ?? db.users.find((u) => u.id === c.customerId)?.name;
    if (opts.detail && order) out.refundable = refundable(order);
  }
  if (opts.detail) {
    out.events = c.events.filter((e) => opts.admin || !e.internal);
    out.evidence = c.evidence.map(({ id, name, at }) => ({ id, name, at }));
  }
  return JSON.parse(JSON.stringify(out)) as Complaint;
}

const SORT = (a: DemoComplaint, b: DemoComplaint) => b.createdAt.localeCompare(a.createdAt);

export function demoMyComplaints(): Complaint[] {
  const db = readDb();
  const user = me(db, ["customer"]);
  return store(db).filter((c) => c.customerId === user.id).sort(SORT).map((c) => view(db, c));
}

export function demoGetComplaint(id: string): Complaint {
  const db = readDb();
  const user = me(db, ["customer", "admin"]);
  return view(db, mine(db, id, user), { detail: true, admin: user.role === "admin" });
}

export function demoOpenComplaint(
  orderId: string,
  body: { category: ComplaintCategory; description: string; requestedAmount?: number },
): Complaint {
  return writeDb((db) => {
    const user = me(db, ["customer"]);
    const order = db.orders.find((o) => o.id === orderId && o.customerId === user.id);
    if (!order) throw new ApiError(404, "Order not found.");
    if (!(body.category in LABELS)) throw new ApiError(400, "Choose what went wrong.");
    const description = (body.description ?? "").trim();
    if (description.length < 10 || description.length > 2000) {
      throw new ApiError(400, "The description must be 10 to 2000 characters.");
    }
    if (order.status === "placed") throw new ApiError(409, "The cafeteria hasn't accepted this order yet. You can cancel it instead.");
    if (body.category === "rider_conduct" && !order.courierId) throw new ApiError(400, "No rider delivered this order.");
    if (body.category === "late_delivery" && order.fulfillment !== "delivery") throw new ApiError(400, "This was a pickup order.");
    if (store(db).some((c) => c.orderId === orderId && OPEN.includes(c.status))) {
      throw new ApiError(409, "You already have an open complaint about this order. Add to it instead.");
    }
    let requested: number | undefined;
    if (body.requestedAmount) {
      requested = Math.round(Number(body.requestedAmount) * 100) / 100;
      if (!(requested > 0)) throw new ApiError(400, "The refund you ask for must be a positive amount in rupees.");
      if (requested > foodTotal(order)) throw new ApiError(400, `You can ask for at most ${formatRs(foodTotal(order))}, what the food cost.`);
    }
    const at = now();
    const c: DemoComplaint = {
      id: uid("cmp"),
      orderId,
      customerId: user.id,
      vendorId: order.vendorId,
      courierId: order.courierId,
      category: body.category,
      description,
      status: "open",
      requestedAmount: requested,
      createdAt: at,
      updatedAt: at,
      events: [],
      evidence: [],
    };
    event(c, "customer", "created", { status: "open", body: description });
    store(db).unshift(c);
    notify(db, { role: "admin" }, `New complaint · ${orderId}`, `${LABELS[c.category]}: ${description.slice(0, 160)}`, "/admin/complaints");
    notifyVendor(db, order.vendorId, `Complaint about ${orderId}`, `${LABELS[c.category]}. J Eats support is looking into it.`, "/cafeteria/orders");
    logEvent(db, "warn", `Complaint ${c.id} opened on ${orderId} (${LABELS[c.category]})`);
    return view(db, c, { detail: true });
  });
}

export function demoAddMessage(id: string, text: string, internal = false): Complaint {
  return writeDb((db) => {
    const user = me(db, ["customer", "admin"]);
    const c = mine(db, id, user);
    const body = (text ?? "").trim();
    if (!body || body.length > 2000) throw new ApiError(400, "The message must be 1 to 2000 characters.");
    if (!OPEN.includes(c.status)) throw new ApiError(409, "This complaint is closed.");
    const asAdmin = user.role === "admin";
    event(c, user.role, "message", { body, internal: asAdmin && internal ? true : undefined });
    if (asAdmin && !internal) {
      notify(db, { userId: c.customerId }, `J Eats support replied · ${c.orderId}`, body.slice(0, 200), "/customer/orders");
    } else if (!asAdmin) {
      notify(db, { role: "admin" }, `Customer replied · ${c.orderId}`, body.slice(0, 200), "/admin/complaints");
    }
    return view(db, c, { detail: true, admin: asAdmin });
  });
}

export async function demoAddEvidence(id: string, file: File): Promise<Complaint> {
  if (!/^image\/(jpeg|png|webp)$/.test(file.type)) throw new ApiError(400, "Attach a JPG, PNG or WebP photo.");
  if (file.size > DEMO_EVIDENCE_BYTES) throw new ApiError(400, "In the browser demo a photo can be up to 300 KB.");
  const dataUrl = await new Promise<string>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result));
    r.onerror = () => reject(new ApiError(400, "The photo could not be read."));
    r.readAsDataURL(file);
  });
  return writeDb((db) => {
    const user = me(db, ["customer"]);
    const c = mine(db, id, user);
    if (!OPEN.includes(c.status)) throw new ApiError(409, "This complaint is closed.");
    if (c.evidence.length >= MAX_EVIDENCE) throw new ApiError(409, "You can attach up to 3 photos.");
    const n = c.evidence.reduce((m, e) => Math.max(m, e.id), 0) + 1;
    const name = file.name.slice(0, 120) || `photo-${n}`;
    c.evidence.push({ id: n, name, at: now(), dataUrl });
    event(c, "customer", "evidence", { body: name });
    return view(db, c, { detail: true });
  });
}

export async function demoEvidence(id: string, evidenceId: number): Promise<Blob> {
  const db = readDb();
  const user = me(db, ["customer", "admin"]);
  const e = mine(db, id, user).evidence.find((x) => x.id === evidenceId);
  if (!e) throw new ApiError(404, "Photo not found.");
  return (await fetch(e.dataUrl)).blob();
}

export function demoAdminComplaints(status: "active" | "all"): Complaint[] {
  const db = readDb();
  me(db, ["admin"]);
  return store(db)
    .filter((c) => status === "all" || OPEN.includes(c.status))
    .sort(SORT)
    .map((c) => view(db, c, { admin: true }));
}

function adminAction(id: string, run: (db: MockDb, c: DemoComplaint, order: Order, admin: DbUser) => void): Complaint {
  return writeDb((db) => {
    const admin = me(db, ["admin"]);
    const c = store(db).find((x) => x.id === id);
    if (!c) throw new ApiError(404, "Complaint not found.");
    const order = db.orders.find((o) => o.id === c.orderId);
    if (!order) throw new ApiError(404, "Order not found.");
    if (!OPEN.includes(c.status)) throw new ApiError(409, "This complaint is already closed.");
    run(db, c, order, admin);
    return view(db, c, { detail: true, admin: true });
  });
}

export function demoInvestigate(id: string, note = ""): Complaint {
  return adminAction(id, (db, c) => {
    if (c.status === "investigating") throw new ApiError(409, "This complaint is already being investigated.");
    c.status = "investigating";
    event(c, "admin", "status", { status: "investigating", body: note.trim() || undefined, internal: note.trim() ? true : undefined });
    notify(db, { userId: c.customerId }, `Complaint update · ${c.orderId}`, "J Eats support is looking into your complaint.", "/customer/orders");
  });
}

export function demoResolve(id: string, response: string, fault: ComplaintFault, refundAmount = 0): Complaint {
  const text = (response ?? "").trim();
  if (text.length < 5 || text.length > 2000) throw new ApiError(400, "The response must be 5 to 2000 characters.");
  const amount = Math.round(Number(refundAmount || 0) * 100) / 100;
  if (!(amount >= 0) || Math.abs(Number(refundAmount || 0) * 100 - Math.round(Number(refundAmount || 0) * 100)) > 1e-6) {
    throw new ApiError(400, "Give the refund in rupees with at most 2 decimals.");
  }
  return adminAction(id, (db, c, order) => {
    if (!FAULTS.includes(fault)) throw new ApiError(400, "Say who was at fault: cafeteria, rider, customer or none.");
    if (amount > 0) {
      if (fault !== "cafeteria") throw new ApiError(409, "A complaint refund comes from the cafeteria, so it needs the cafeteria at fault.");
      if (order.status !== "delivered") throw new ApiError(409, "Only delivered orders are refunded here. Cancelled orders follow the cancellation rules.");
      const cap = refundable(order);
      if (amount > cap) throw new ApiError(409, cap > 0 ? `At most ${formatRs(cap)} can be refunded on this order.` : "Nothing more can be refunded on this order.");
      const refundId = `rf_${c.id}`;
      order.refunds = [
        ...(order.refunds ?? []),
        { id: refundId, kind: "complaint", complaintId: c.id, source: "wallet", destination: "wallet", amount, status: "completed", createdAt: now() },
      ];
      const refunded = order.refunds.filter((r) => r.status !== "failed").reduce((n, r) => n + r.amount, 0);
      order.paymentStatus = refunded >= foodTotal(order) ? "refunded" : "part_refunded";
      // Same money path as the API: the customer's wallet gets it, the cafeteria's J Eats balance pays it.
      walletTxn(db, c.customerId, { label: `Complaint refund · ${order.id}`, amount, type: "credit", kind: "refund", ref: order.id });
      addLedger(db, { ref: order.id, party: `${order.customerName ?? "Customer"} (from ${order.vendorName ?? "cafeteria"})`, amount, type: "refund" });
      c.refundId = refundId;
      c.refundAmount = amount;
    }
    c.status = "resolved";
    c.fault = fault;
    c.response = text;
    c.resolvedAt = now();
    event(c, "admin", "status", { status: "resolved", body: text });
    if (amount > 0) {
      event(c, "admin", "refund", { body: `${formatRs(amount)} refunded to the customer's wallet.` });
      notifyVendor(db, order.vendorId, `Complaint refund charged · ${order.id}`,
        `J Eats found a problem with ${order.id} (${LABELS[c.category]}) and refunded ${formatRs(amount)} to the customer from your J Eats balance.`, "/cafeteria/earnings");
    }
    notify(db, { userId: c.customerId }, `Complaint resolved · ${order.id}`,
      `${amount > 0 ? `${formatRs(amount)} is back in your J Eats wallet. ` : ""}${text.slice(0, 200)}`, "/customer/orders");
    logEvent(db, "info", `Complaint ${c.id} resolved (${fault}${amount > 0 ? `, ${formatRs(amount)} refund` : ""})`);
  });
}

export function demoReject(id: string, response: string): Complaint {
  const text = (response ?? "").trim();
  if (text.length < 5 || text.length > 2000) throw new ApiError(400, "The reason must be 5 to 2000 characters.");
  return adminAction(id, (db, c) => {
    c.status = "rejected";
    c.response = text;
    c.fault = c.fault ?? "none";
    c.resolvedAt = now();
    event(c, "admin", "status", { status: "rejected", body: text });
    notify(db, { userId: c.customerId }, `Complaint closed · ${c.orderId}`, text.slice(0, 200), "/customer/orders");
  });
}
