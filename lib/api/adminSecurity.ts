/**
 * Admin Security Centre (Campus Shield Phase F).
 * Live API only — mock mode returns empty safe placeholders.
 */
import { apiFetch, isLive } from "./client";
import { delay } from "../utils";

export type SecuritySummary = {
  windowHours: number;
  totalEvents: number;
  failedLogins: number;
  mfaFailures: number;
  rateLimited: number;
  openAlerts: number;
  criticalAlerts: number;
  activeSessions: number;
  recentAdminActions: SecurityAuditEvent[];
  recentAlerts: SecurityAlert[];
};

export type SecurityAuditEvent = {
  id: string;
  occurredAt: string;
  actorType?: string;
  actorId?: string;
  actorRole?: string;
  action: string;
  targetType?: string;
  targetId?: string;
  outcome: string;
  reasonCode?: string;
  requestId?: string;
  sessionId?: string;
  meta?: Record<string, unknown>;
};

export type SecurityAlert = {
  id: string;
  createdAt: string;
  lastSeenAt: string;
  severity: "info" | "warning" | "critical";
  category: string;
  title: string;
  body: string;
  actorId?: string;
  targetType?: string;
  targetId?: string;
  auditEventId?: string;
  status: "open" | "acknowledged" | "closed";
  count: number;
};

export type AdminSessionRow = {
  id: string;
  userId: string;
  userName: string;
  userRole: string;
  device: string;
  network: string | null;
  createdAt: string;
  lastSeenAt: string;
  expiresAt: string;
  idleMinutes: number;
  mfa: boolean;
  reauthAt?: string | null;
};

export type AdminMfaStatus = {
  userId: string;
  role: string;
  name: string;
  status: string;
  mfaAvailable: boolean;
  enabled: boolean;
  methods: string[];
  preferred?: string | null;
  recoveryCodesRemaining: number;
  required: boolean;
};

const emptySummary = (): SecuritySummary => ({
  windowHours: 24,
  totalEvents: 0,
  failedLogins: 0,
  mfaFailures: 0,
  rateLimited: 0,
  openAlerts: 0,
  criticalAlerts: 0,
  activeSessions: 0,
  recentAdminActions: [],
  recentAlerts: [],
});

export async function getSecuritySummary(): Promise<SecuritySummary> {
  if (!isLive("admin")) {
    await delay(80);
    return emptySummary();
  }
  return apiFetch("/admin/security/summary");
}

export async function listSecurityAlerts(params: {
  status?: string;
  severity?: string;
  category?: string;
  limit?: number;
  offset?: number;
} = {}): Promise<SecurityAlert[]> {
  if (!isLive("admin")) {
    await delay(80);
    return [];
  }
  const q = new URLSearchParams();
  if (params.status) q.set("status", params.status);
  if (params.severity) q.set("severity", params.severity);
  if (params.category) q.set("category", params.category);
  if (params.limit != null) q.set("limit", String(params.limit));
  if (params.offset != null) q.set("offset", String(params.offset));
  const qs = q.toString();
  return apiFetch(`/admin/security/alerts${qs ? `?${qs}` : ""}`);
}

export async function acknowledgeSecurityAlert(id: string): Promise<SecurityAlert> {
  return apiFetch(`/admin/security/alerts/${encodeURIComponent(id)}/acknowledge`, { method: "POST", body: "{}" });
}

export async function listSecurityAudit(params: {
  action?: string;
  actorId?: string;
  targetType?: string;
  targetId?: string;
  outcome?: string;
  from?: string;
  to?: string;
  limit?: number;
  offset?: number;
} = {}): Promise<SecurityAuditEvent[]> {
  if (!isLive("admin")) {
    await delay(80);
    return [];
  }
  const q = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v != null && v !== "") q.set(k, String(v));
  });
  const qs = q.toString();
  return apiFetch(`/admin/security-audit${qs ? `?${qs}` : ""}`);
}

export async function listUserSessionsAdmin(userId: string): Promise<{ userId: string; sessions: AdminSessionRow[] }> {
  if (!isLive("admin")) {
    await delay(80);
    return { userId, sessions: [] };
  }
  return apiFetch(`/admin/security/sessions?userId=${encodeURIComponent(userId)}`);
}

export async function revokeUserSessionAdmin(sessionId: string, confirm = false): Promise<void> {
  await apiFetch(`/admin/security/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
    body: JSON.stringify({ confirm }),
  });
}

export async function revokeAllUserSessionsAdmin(userId: string): Promise<{ ok: boolean; keptCurrent: boolean }> {
  return apiFetch(`/admin/security/users/${encodeURIComponent(userId)}/sessions/revoke-all`, {
    method: "POST",
    body: JSON.stringify({ confirm: true }),
  });
}

export async function getUserMfaAdmin(userId: string): Promise<AdminMfaStatus> {
  if (!isLive("admin")) {
    await delay(80);
    return {
      userId,
      role: "customer",
      name: "Demo",
      status: "active",
      mfaAvailable: false,
      enabled: false,
      methods: [],
      recoveryCodesRemaining: 0,
      required: false,
    };
  }
  return apiFetch(`/admin/security/users/${encodeURIComponent(userId)}/mfa`);
}
