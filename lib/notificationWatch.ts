import type { Notification } from "./types";

/**
 * Which notifications are new since the last look: unread ones whose id hasn't been
 * seen. `seen` null means first look: everything is remembered, nothing is new
 * (so opening the app doesn't replay old alerts). Newest first, as the list comes.
 */
export function freshNotifications(
  list: Notification[],
  seen: Set<string> | null,
): { fresh: Notification[]; seen: Set<string> } {
  const next = new Set(seen ?? []);
  const fresh: Notification[] = [];
  for (const n of list) {
    if (!next.has(n.id) && seen !== null && !n.read) fresh.push(n);
    next.add(n.id);
  }
  // Keep the memory small: only ids still in the list matter.
  const ids = new Set(list.map((n) => n.id));
  for (const id of next) if (!ids.has(id)) next.delete(id);
  return { fresh, seen: next };
}
