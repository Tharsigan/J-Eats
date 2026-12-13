/* J Eats service worker: phone notifications.
 *
 * - push: a Web Push from the J Eats API (backend/push.py) with {title, body, href, type, tag}.
 *   When J Eats is open and visible, the page already shows the same alert as a popup, so
 *   Chrome-family browsers skip the tray (they allow that while a page is visible). Safari
 *   requires every push to show a notification, so it always does.
 * - notificationclick: focus an open J Eats window on the notification's page, or open one.
 *
 * No caching: the app always loads fresh from the network.
 */
const ICON = "/icons/icon-192.png";
const BADGE = "/images/logo-mark-light.png";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

function isSafari() {
  const ua = self.navigator.userAgent || "";
  return /Safari\//.test(ua) && !/Chrome\/|Chromium\/|Edg\//.test(ua);
}

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (e) {
    data = { title: "J Eats", body: event.data ? event.data.text() : "" };
  }
  const title = data.title || "J Eats";
  const options = {
    body: data.body || "",
    tag: data.tag || undefined,
    renotify: Boolean(data.tag),
    icon: ICON,
    badge: BADGE,
    data: { href: data.href || "/" },
    vibrate: [80, 40, 80],
  };
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((wins) => {
      const visible = wins.some((w) => w.visibilityState === "visible");
      if (visible && !isSafari()) {
        wins.forEach((w) => w.postMessage({ type: "jeats-push", payload: data }));
        return undefined;
      }
      return self.registration.showNotification(title, options);
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const href = (event.notification.data && event.notification.data.href) || "/";
  const target = new URL(href, self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((wins) => {
      const same = wins.find((w) => new URL(w.url).origin === self.location.origin);
      if (same) {
        return same.focus().then((w) => (w && "navigate" in w ? w.navigate(target) : undefined));
      }
      return self.clients.openWindow(target);
    }),
  );
});
