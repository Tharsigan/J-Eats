import { apiFetch, apiFetchBlob, isLive } from "./client";
import {
  demoAddEvidence,
  demoAddMessage,
  demoAdminComplaints,
  demoEvidence,
  demoGetComplaint,
  demoInvestigate,
  demoMyComplaints,
  demoOpenComplaint,
  demoReject,
  demoResolve,
} from "../mock-db/complaints";
import { delay } from "../utils";

/**
 * Customer complaints answered by J Eats support (backend routes/complaints.py). In the browser
 * demo the same rules run on the demo's own storage (lib/mock-db/complaints.ts).
 */
export type ComplaintCategory =
  | "missing_item"
  | "wrong_item"
  | "food_quality"
  | "late_delivery"
  | "rider_conduct"
  | "refund_issue"
  | "payment_issue"
  | "other";

export const COMPLAINT_CATEGORIES: { id: ComplaintCategory; label: string }[] = [
  { id: "missing_item", label: "Missing item" },
  { id: "wrong_item", label: "Wrong item" },
  { id: "food_quality", label: "Food quality" },
  { id: "late_delivery", label: "Late delivery" },
  { id: "rider_conduct", label: "Rider conduct" },
  { id: "refund_issue", label: "Refund problem" },
  { id: "payment_issue", label: "Payment problem" },
  { id: "other", label: "Other" },
];

export type ComplaintStatus = "open" | "investigating" | "resolved" | "rejected";
export type ComplaintFault = "cafeteria" | "rider" | "customer" | "none";

export type ComplaintEvent = {
  kind: "created" | "status" | "message" | "evidence" | "refund";
  status?: ComplaintStatus;
  body?: string;
  by: string;
  internal?: boolean;
  at: string;
};

export type Complaint = {
  id: string;
  orderId: string;
  category: ComplaintCategory;
  categoryLabel: string;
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
  vendorName?: string;
  customerName?: string;
  customerId?: string;
  /** Admins: the most a complaint refund can still give on this order. */
  refundable?: number;
  events?: ComplaintEvent[];
  evidence?: { id: number; name: string; at: string }[];
};

export async function listMyComplaints(): Promise<Complaint[]> {
  if (!isLive("orders")) return delay(80).then(demoMyComplaints);
  return apiFetch("/complaints/mine");
}

export async function getComplaint(id: string): Promise<Complaint> {
  if (!isLive("orders")) return delay(60).then(() => demoGetComplaint(id));
  return apiFetch(`/complaints/${id}`);
}

export async function openComplaint(
  orderId: string,
  body: { category: ComplaintCategory; description: string; requestedAmount?: number },
): Promise<Complaint> {
  if (!isLive("orders")) return delay(200).then(() => demoOpenComplaint(orderId, body));
  return apiFetch(`/orders/${orderId}/complaints`, { method: "POST", body: JSON.stringify(body) });
}

export async function addComplaintMessage(id: string, body: string, internal = false): Promise<Complaint> {
  if (!isLive("orders")) return delay(120).then(() => demoAddMessage(id, body, internal));
  return apiFetch(`/complaints/${id}/messages`, { method: "POST", body: JSON.stringify({ body, internal }) });
}

export async function addComplaintEvidence(id: string, file: File): Promise<Complaint> {
  if (!isLive("orders")) return demoAddEvidence(id, file);
  const form = new FormData();
  form.append("file", file);
  return apiFetch(`/complaints/${id}/evidence`, { method: "POST", body: form });
}

export async function getComplaintEvidence(id: string, evidenceId: number): Promise<Blob> {
  if (!isLive("orders")) return demoEvidence(id, evidenceId);
  return apiFetchBlob(`/complaints/${id}/evidence/${evidenceId}`);
}

export async function listAdminComplaints(status: "active" | "all" = "active"): Promise<Complaint[]> {
  if (!isLive("admin")) return delay(80).then(() => demoAdminComplaints(status));
  return apiFetch(status === "active" ? "/admin/complaints?status=active" : "/admin/complaints");
}

export async function investigateComplaint(id: string, note = ""): Promise<Complaint> {
  if (!isLive("admin")) return delay(150).then(() => demoInvestigate(id, note));
  return apiFetch(`/admin/complaints/${id}/investigate`, { method: "POST", body: JSON.stringify({ note }) });
}

export async function resolveComplaint(id: string, response: string, fault: ComplaintFault, refundAmount = 0): Promise<Complaint> {
  if (!isLive("admin")) return delay(200).then(() => demoResolve(id, response, fault, refundAmount));
  return apiFetch(`/admin/complaints/${id}/resolve`, { method: "POST", body: JSON.stringify({ response, fault, refundAmount }) });
}

export async function rejectComplaint(id: string, response: string): Promise<Complaint> {
  if (!isLive("admin")) return delay(150).then(() => demoReject(id, response));
  return apiFetch(`/admin/complaints/${id}/reject`, { method: "POST", body: JSON.stringify({ response }) });
}
