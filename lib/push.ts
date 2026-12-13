"use client";

/**
 * Alerts on this phone or browser.
 *
 * - The service worker (public/sw.js) shows phone notifications and opens the
 *   right page when one is tapped.
 * - With the live API and VAPID keys on the server, turning alerts on also
 *   subscribes this browser to Web Push, so alerts arrive with the app closed.
 * - Without them (browser demo, or keys not set) alerts still show while J Eats
 *   is open in another tab or app (NotificationPopups shows them through the
 *   service worker).
 *
 * iPhone: Safari only offers notifications once J Eats is added to the Home Screen
 * (iOS 16.4+). `pushStatus()` says so, so the prompt can explain it.
 */
import { deletePushSubscription, getPushConfig, savePushSubscription } from "./api/notifications";

export type PushStatus = "unsupported" | "ios-needs-home-screen" | "denied" | "off" | "on";

const SW_URL = "/sw.js";
/** Set when the user turns alerts off in Profile (the browser permission can't be taken back from a page). */
const OFF_KEY = "jeats-push-off";

function turnedOff(): boolean {
  try {
    return localStorage.getItem(OFF_KEY) === "1";
  } catch {
    return false;
  }
}

function setTurnedOff(off: boolean) {
  try {
    if (off) {
      localStorage.setItem(OFF_KEY, "1");
      localStorage.setItem("jeats-push-prompt-dismissed", "1"); // and don't ask again under the header
    }
    else localStorage.removeItem(OFF_KEY);
  } catch {
    // storage unavailable
  }
}

export function isIos(): boolean {
  if (typeof navigator === "undefined") return false;
  return /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

export function isStandalone(): boolean {
  if (typeof window === "undefined") return false;
  return window.matchMedia?.("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true;
}

export async function registerServiceWorker(): Promise<ServiceWorkerRegistration | null> {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return null;
  try {
    return await navigator.serviceWorker.register(SW_URL, { scope: "/" });
  } catch {
    return null;
  }
}

async function registration(): Promise<ServiceWorkerRegistration | null> {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return null;
  return (await navigator.serviceWorker.getRegistration("/")) ?? (await registerServiceWorker());
}

export async function pushStatus(): Promise<PushStatus> {
  if (typeof window === "undefined") return "unsupported";
  if (!("Notification" in window) || !("serviceWorker" in navigator)) {
    return isIos() && !isStandalone() ? "ios-needs-home-screen" : "unsupported";
  }
  if (Notification.permission === "denied") return "denied";
  if (Notification.permission !== "granted" || turnedOff()) return "off";
  return "on";
}

function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const pad = "=".repeat((4 - (base64url.length % 4)) % 4);
  const raw = atob((base64url + pad).replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

function deviceLabel(): string {
  const ua = navigator.userAgent;
  const os = /Android/.test(ua) ? "Android" : isIos() ? "iPhone" : /Mac/.test(ua) ? "Mac" : /Windows/.test(ua) ? "Windows" : "Device";
  const browser = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "Browser";
  return `${os} ${browser}`;
}

/**
 * Ask for permission (call from a tap) and subscribe to Web Push when the server offers it.
 * Returns "on" (alerts on, server push too when available), or why not.
 */
export async function enablePush(): Promise<PushStatus> {
  const before = await pushStatus();
  if (before === "unsupported" || before === "ios-needs-home-screen" || before === "denied") return before;
  const permission = Notification.permission === "granted" ? "granted" : await Notification.requestPermission();
  if (permission !== "granted") return permission === "denied" ? "denied" : "off";
  setTurnedOff(false);
  await syncPushSubscription();
  return "on";
}

/** With permission granted, make sure the server holds this browser's subscription. Safe to call often. */
export async function syncPushSubscription(): Promise<boolean> {
  try {
    if (typeof window === "undefined" || !("Notification" in window) || Notification.permission !== "granted") return false;
    if (turnedOff()) return false;
    const reg = await registration();
    if (!reg || !("pushManager" in reg)) return false;
    const existing = await reg.pushManager.getSubscription();
    const config = await getPushConfig(existing?.endpoint);
    if (!config.enabled || !config.publicKey) return false;
    if (existing && config.subscribed) return true;
    const sub =
      existing ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(config.publicKey) }));
    await savePushSubscription(sub.toJSON(), deviceLabel());
    return true;
  } catch {
    return false; // the in-app popups still work
  }
}

/**
 * Turn server push off for this browser. `remember` (the switch in Profile) also stops the
 * in-app watcher's tray alerts until turned on again; sign-out doesn't, so the next account
 * on this phone gets alerts once it signs in.
 */
export async function disablePush({ remember = false }: { remember?: boolean } = {}): Promise<void> {
  if (remember) setTurnedOff(true);
  try {
    const reg = await registration();
    const sub = await reg?.pushManager?.getSubscription();
    if (sub) {
      await deletePushSubscription(sub.endpoint).catch(() => undefined);
      await sub.unsubscribe().catch(() => undefined);
    }
  } catch {
    // nothing to undo
  }
}

/** Show a phone notification through the service worker (used while the page is hidden and push is off). */
export async function showLocalNotification(title: string, body: string, href: string, tag: string): Promise<boolean> {
  try {
    if (!("Notification" in window) || Notification.permission !== "granted" || turnedOff()) return false;
    const reg = await registration();
    if (!reg) return false;
    await reg.showNotification(title, { body, tag, data: { href }, icon: "/images/logo-mark-light.png", badge: "/images/logo-mark-light.png" });
    return true;
  } catch {
    return false;
  }
}

/** True when this browser has a server push subscription (so the server already sends the phone alert). */
export async function hasPushSubscription(): Promise<boolean> {
  try {
    const reg = await navigator.serviceWorker?.getRegistration("/");
    return Boolean(await reg?.pushManager?.getSubscription());
  } catch {
    return false;
  }
}
