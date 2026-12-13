"use client";

import { listNotifications, subscribeToNotifications } from "@/lib/api/notifications";
import { freshNotifications } from "@/lib/notificationWatch";
import { hasPushSubscription, showLocalNotification, syncPushSubscription } from "@/lib/push";
import { popupKind, usePopupStore } from "@/lib/stores/popups";
import { useAuthStore } from "@/lib/stores/auth";
import { DB_EVENT } from "@/lib/mock-db/db";
import { PUSH_EVENT } from "./ServiceWorkerRegistrar";
import { useEffect, useRef } from "react";

/** Fired on window whenever new notifications arrive, so live views (the ETA bar) refresh at once. */
export const NOTIFICATIONS_EVENT = "jeats:notifications";

const POLL_MS = 15_000;

/**
 * Turns every new notification into a popup on whatever page the user is on:
 * order updates, the rider's or the customer's messages and actions. While the
 * page is hidden (another app or tab) and this browser has no server push, the
 * same alert goes to the phone's notification tray through the service worker.
 *
 * The first load only remembers what's already there: nothing old pops up.
 */
export function NotificationPopups() {
  const show = usePopupStore((s) => s.show);
  const userId = useAuthStore((s) => s.user?.id);
  const seen = useRef<Set<string> | null>(null);
  const busy = useRef(false);

  useEffect(() => {
    if (!userId) return;
    seen.current = null;
    let stopped = false;

    async function check() {
      if (busy.current || stopped) return;
      busy.current = true;
      try {
        const list = await listNotifications();
        if (stopped) return;
        const { fresh, seen: next } = freshNotifications(list, seen.current);
        seen.current = next;
        if (!fresh.length) return;
        window.dispatchEvent(new CustomEvent(NOTIFICATIONS_EVENT));
        const pushed = document.hidden ? await hasPushSubscription() : false;
        for (const n of fresh.slice(0, 3).reverse()) {
          show({ title: n.title, body: n.body, href: n.href, kind: popupKind(n) });
          // Hidden page and no server push: the service worker puts it in the notification tray.
          if (document.hidden && !pushed) void showLocalNotification(n.title, n.body, n.href ?? "/", n.id);
        }
      } catch {
        // offline or signed out: try again at the next tick
      } finally {
        busy.current = false;
      }
    }

    void check();
    void syncPushSubscription(); // keeps the server's copy of this browser's subscription current
    const stopStream = subscribeToNotifications(() => void check());
    const timer = window.setInterval(() => void check(), POLL_MS);
    const onDb = () => void check(); // browser demo: every write to the demo database
    const onVisible = () => !document.hidden && void check();
    window.addEventListener(DB_EVENT, onDb);
    window.addEventListener(PUSH_EVENT, onDb);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      stopStream();
      window.clearInterval(timer);
      window.removeEventListener(DB_EVENT, onDb);
      window.removeEventListener(PUSH_EVENT, onDb);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [userId, show]);

  return null;
}
