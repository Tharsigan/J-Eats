import { ApiError, apiFetch, apiFetchBlob, isLive } from "./client";

/** Customer complaints answered by J Eats support (backend routes/complaints.py). Live mode only. */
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

const LIVE_ONLY = "Complaints need the live backend.";

export async function listMyComplaints(): Promise<Complaint[]> {
  if (!isLive("orders")) return [];
  return apiFetch("/complaints/mine");
}

export async function getComplaint(id: string): Promise<Complaint> {
  return apiFetch(`/complaints/${id}`);
}

export async function openComplaint(
  orderId: string,
  body: { category: ComplaintCategory; description: string; requestedAmount?: number },
): Promise<Complaint> {
  if (!isLive("orders")) throw new ApiError(409, LIVE_ONLY);
  return apiFetch(`/orders/${orderId}/complaints`, { method: "POST", body: JSON.stringify(body) });
}

export async function addComplaintMessage(id: string, body: string, internal = false): Promise<Complaint> {
  return apiFetch(`/complaints/${id}/messages`, { method: "POST", body: JSON.stringify({ body, internal }) });
}

export async function addComplaintEvidence(id: string, file: File): Promise<Complaint> {
  const form = new FormData();
  form.append("file", file);
  return apiFetch(`/complaints/${id}/evidence`, { method: "POST", body: form });
}

export async function getComplaintEvidence(id: string, evidenceId: number): Promise<Blob> {
  return apiFetchBlob(`/complaints/${id}/evidence/${evidenceId}`);
}

export async function listAdminComplaints(status: "active" | "all" = "active"): Promise<Complaint[]> {
  if (!isLive("admin")) return [];
  return apiFetch(status === "active" ? "/admin/complaints?status=active" : "/admin/complaints");
}

export async function investigateComplaint(id: string, note = ""): Promise<Complaint> {
  return apiFetch(`/admin/complaints/${id}/investigate`, { method: "POST", body: JSON.stringify({ note }) });
}

export async function resolveComplaint(id: string, response: string, fault: ComplaintFault, refundAmount = 0): Promise<Complaint> {
  return apiFetch(`/admin/complaints/${id}/resolve`, { method: "POST", body: JSON.stringify({ response, fault, refundAmount }) });
}

export async function rejectComplaint(id: string, response: string): Promise<Complaint> {
  return apiFetch(`/admin/complaints/${id}/reject`, { method: "POST", body: JSON.stringify({ response }) });
}
