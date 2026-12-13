import { readDb, writeDb, type MockDb } from "../mock-db/db";
import type { Notification, NotificationPreference, Role } from "../types";
import { API_BASE, apiFetch, currentSession, isLive } from "./client";

function visibleTo(db: MockDb, userId: string, role: string) {
  const prefs = db.notificationPrefs?.[userId] ?? {};
  return db.notifications.filter(
    (n) =>
      (n.userId === userId || (!n.userId && n.role === role)) &&
      !(n.dismissedBy ?? []).includes(userId) &&
      !(n.category && prefs[n.category]?.inApp === false),
  );
}

function isRead(n: Notification, userId: string) {
  return n.userId ? n.read : (n.readBy ?? []).includes(userId);
}

export async function listNotifications(): Promise<Notification[]> {
  if (!isLive("notifications")) {
    const session = currentSession();
    if (!session) return [];
    const db = readDb();
    return visibleTo(db, session.userId, session.role)
      .slice(0, 40)
      .map((n) => ({ ...n, read: isRead(n, session.userId) }));
  }
  // Signed-out visitors have no notifications (and no token to send).
  if (!currentSession()) return [];
  return apiFetch("/notifications");
}

export async function getUnreadCount(): Promise<number> {
  if (!isLive("notifications")) {
    const session = currentSession();
    if (!session) return 0;
    return visibleTo(readDb(), session.userId, session.role).filter((n) => !isRead(n, session.userId)).length;
  }
  if (!currentSession()) return 0;
  const res = await apiFetch<{ unread: number }>("/notifications/unread-count");
  return res.unread;
}

export async function markNotificationRead(id: string) {
  if (!isLive("notifications")) {
    const session = currentSession();
    if (!session) return;
    writeDb((db) => {
      const n = db.notifications.find((x) => x.id === id);
      if (!n) return;
      if (n.userId) n.read = true;
      else n.readBy = [...new Set([...(n.readBy ?? []), session.userId])];
    });
    return;
  }
  if (!currentSession()) return;
  await apiFetch(`/notifications/${encodeURIComponent(id)}/read`, { method: "POST" });
}

export async function markAllNotificationsRead() {
  if (!isLive("notifications")) {
    const session = currentSession();
    if (!session) return;
    writeDb((db) => {
      visibleTo(db, session.userId, session.role).forEach((n) => {
        if (n.userId) n.read = true;
        else n.readBy = [...new Set([...(n.readBy ?? []), session.userId])];
      });
    });
    return;
  }
  if (!currentSession()) return;
  await apiFetch("/notifications/read-all", { method: "POST" });
}

/** Remove one notification from my list (a role-wide one is only hidden for me). */
export async function deleteNotification(id: string) {
  if (!isLive("notifications")) {
    const session = currentSession();
    if (!session) return;
    writeDb((db) => {
      const n = db.notifications.find((x) => x.id === id);
      if (!n) return;
      if (n.userId) db.notifications = db.notifications.filter((x) => x.id !== id);
      else n.dismissedBy = [...new Set([...(n.dismissedBy ?? []), session.userId])];
    });
    return;
  }
  if (!currentSession()) return;
  await apiFetch(`/notifications/${encodeURIComponent(id)}`, { method: "DELETE" });
}

// ----------------------------------------------------------------- preferences
type MockCategory = Omit<NotificationPreference, "inApp" | "email"> & { roles: Role[]; emailDefault: boolean };

/** Same list as backend/notifier.py, for the demo database. */
const MOCK_CATEGORIES: MockCategory[] = [
  { category: "account", label: "Account", description: "Your account being approved or rejected.", roles: ["customer", "courier", "cafeteria"], emailAvailable: true, emailDefault: true, locked: true },
  { category: "orders", label: "Order updates", description: "Your order being accepted, prepared, ready, on the way, delivered or cancelled.", roles: ["customer"], emailAvailable: false, emailDefault: false, locked: false },
  { category: "payments", label: "Payments and receipts", description: "Receipts, refunds, top-ups and card payments.", roles: ["customer"], emailAvailable: true, emailDefault: true, locked: false },
  { category: "deliveries", label: "Delivery jobs", description: "New delivery jobs, jobs released and pickups.", roles: ["courier"], emailAvailable: false, emailDefault: false, locked: false },
  { category: "kitchen", label: "Orders and stock", description: "New, cancelled and rescheduled orders, riders, low stock and sold out items.", roles: ["cafeteria"], emailAvailable: false, emailDefault: false, locked: false },
  { category: "reviews", label: "Reviews and ratings", description: "New reviews of your food, and cleanliness or delivery ratings.", roles: ["cafeteria", "courier"], emailAvailable: false, emailDefault: false, locked: false },
  { category: "payouts", label: "Earnings and payouts", description: "Earnings (delivery fees or food sales), payout decisions and payments from J Eats.", roles: ["courier", "cafeteria"], emailAvailable: true, emailDefault: true, locked: false },
  { category: "announcements", label: "Announcements", description: "Queue updates and ordering opening or pausing.", roles: ["customer"], emailAvailable: false, emailDefault: false, locked: false },
  { category: "admin", label: "Admin alerts", description: "New applications, payout requests, card refunds to send and locked handovers.", roles: ["admin"], emailAvailable: false, emailDefault: false, locked: false },
];

function mockPreferences(db: MockDb, userId: string, role: string): NotificationPreference[] {
  const saved = db.notificationPrefs?.[userId] ?? {};
  return MOCK_CATEGORIES.filter((c) => c.roles.includes(role as Role)).map((c) => ({
    category: c.category,
    label: c.label,
    description: c.description,
    emailAvailable: c.emailAvailable,
    locked: c.locked,
    inApp: c.locked ? true : (saved[c.category]?.inApp ?? true),
    email: c.locked ? true : c.emailAvailable && (saved[c.category]?.email ?? c.emailDefault),
  }));
}

export async function getNotificationPreferences(): Promise<NotificationPreference[]> {
  if (!isLive("notifications")) {
    const session = currentSession();
    if (!session) return [];
    return mockPreferences(readDb(), session.userId, session.role);
  }
  if (!currentSession()) return [];
  return apiFetch("/notifications/preferences");
}

export async function saveNotificationPreferences(
  changes: { category: string; inApp?: boolean; email?: boolean }[],
): Promise<NotificationPreference[]> {
  if (!isLive("notifications")) {
    const session = currentSession();
    if (!session) return [];
    return writeDb((db) => {
      const mine = { ...(db.notificationPrefs?.[session.userId] ?? {}) };
      for (const c of changes) {
        const current = mockPreferences(db, session.userId, session.role).find((p) => p.category === c.category);
        if (!current || current.locked) continue;
        mine[c.category] = { inApp: c.inApp ?? current.inApp, email: current.emailAvailable && (c.email ?? current.email) };
      }
      db.notificationPrefs = { ...(db.notificationPrefs ?? {}), [session.userId]: mine };
      return mockPreferences(db, session.userId, session.role);
    });
  }
  return apiFetch("/notifications/preferences", { method: "PUT", body: JSON.stringify({ preferences: changes }) });
}

// ----------------------------------------------------------------- live updates
/**
 * Listen for changes to my notifications with Server-Sent Events (live mode only).
 * Calls `onChange(unread)` when the list changes. Reconnects on its own, with a
 * fresh ticket, when the server closes the stream or the connection drops.
 * Returns a function that stops listening. Views keep polling as a fallback.
 */
export function subscribeToNotifications(onChange: (unread: number) => void): () => void {
  if (!isLive("notifications") || typeof window === "undefined" || typeof EventSource === "undefined") {
    return () => {};
  }
  let source: EventSource | null = null;
  let timer: number | undefined;
  let stopped = false;
  let failures = 0;

  const retry = () => {
    source?.close();
    source = null;
    if (stopped) return;
    failures += 1;
    timer = window.setTimeout(connect, Math.min(60_000, 2_000 * 2 ** Math.min(failures, 5)));
  };

  async function connect() {
    if (stopped || !currentSession()) return;
    try {
      const { ticket } = await apiFetch<{ ticket: string }>("/notifications/stream-ticket", { method: "POST" });
      if (stopped) return;
      source = new EventSource(`${API_BASE}/notifications/stream?ticket=${encodeURIComponent(ticket)}`);
      source.addEventListener("notifications", (e) => {
        failures = 0;
        try {
          onChange((JSON.parse((e as MessageEvent).data) as { unread: number }).unread);
        } catch {
          // ignore a malformed event
        }
      });
      source.addEventListener("bye", (e) => {
        const reason = (() => {
          try {
            return (JSON.parse((e as MessageEvent).data) as { reason?: string }).reason;
          } catch {
            return undefined;
          }
        })();
        source?.close();
        source = null;
        if (reason === "reconnect" && !stopped) timer = window.setTimeout(connect, 500);
      });
      // A dropped connection or a refused ticket: ask for a new ticket and try again later.
      source.onerror = retry;
    } catch {
      retry();
    }
  }

  void connect();
  return () => {
    stopped = true;
    if (timer) window.clearTimeout(timer);
    source?.close();
  };
}

// ----------------------------------------------------------------- phone notifications (Web Push)
export type PushConfig = { enabled: boolean; publicKey: string | null; subscribed?: boolean | null };

/** Whether the server can send phone notifications (VAPID keys set). The browser demo never can. */
export async function getPushConfig(endpoint?: string): Promise<PushConfig> {
  if (!isLive("notifications") || !currentSession()) return { enabled: false, publicKey: null };
  return apiFetch(`/notifications/push/config${endpoint ? `?endpoint=${encodeURIComponent(endpoint)}` : ""}`);
}

export async function savePushSubscription(subscription: PushSubscriptionJSON, device?: string) {
  if (!isLive("notifications") || !currentSession()) return;
  await apiFetch("/notifications/push/subscription", { method: "POST", body: JSON.stringify({ subscription, device }) });
}

export async function deletePushSubscription(endpoint?: string) {
  if (!isLive("notifications") || !currentSession()) return;
  await apiFetch("/notifications/push/subscription", { method: "DELETE", body: JSON.stringify({ endpoint }) });
}
