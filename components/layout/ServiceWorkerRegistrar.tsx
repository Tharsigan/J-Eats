"use client";

import { registerServiceWorker } from "@/lib/push";
import { useEffect } from "react";

/** Fired on window when a push arrives while J Eats is visible: NotificationPopups checks at once. */
export const PUSH_EVENT = "jeats:push";

/**
 * Registers public/sw.js (phone notifications) once per page load. A push that
 * arrives while the page is visible skips the tray (the service worker posts it
 * here instead), and the popup watcher shows it in the app.
 */
export function ServiceWorkerRegistrar() {
  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    void registerServiceWorker();
    const onMessage = (e: MessageEvent) => {
      if ((e.data as { type?: string } | null)?.type === "jeats-push") window.dispatchEvent(new CustomEvent(PUSH_EVENT));
    };
    navigator.serviceWorker.addEventListener("message", onMessage);
    return () => navigator.serviceWorker.removeEventListener("message", onMessage);
  }, []);
  return null;
}
