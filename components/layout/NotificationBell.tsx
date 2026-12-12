"use client";

import {
  deleteNotification,
  getUnreadCount,
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
  subscribeToNotifications,
} from "@/lib/api/notifications";
import { useApi } from "@/lib/hooks/useApi";
import { cn, timeAgo } from "@/lib/utils";
import { Bell, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

export function NotificationBell({ className }: { className?: string }) {
  const router = useRouter();
  const { data, reload } = useApi(listNotifications);
  const { data: count, setData: setCount } = useApi(getUnreadCount);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const items = data ?? [];
  // The server's count covers more than the newest 40 shown here.
  const unread = count ?? items.filter((n) => !n.read).length;

  // Live updates (Server-Sent Events) on top of the 15 s polling in useApi.
  useEffect(
    () =>
      subscribeToNotifications((n) => {
        setCount(n);
        void reload();
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={cn(
          "relative inline-flex h-9 w-9 items-center justify-center rounded-full border border-border bg-surface text-muted transition-colors hover:border-border-strong hover:text-text",
          className,
        )}
        aria-label={`Notifications${unread ? ` (${unread} unread)` : ""}`}
        aria-expanded={open}
      >
        <Bell className="h-4 w-4" />
        {unread > 0 && (
          <span className="absolute -right-1.5 -top-1.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-brand px-1 text-[10px] font-bold text-on-brand ring-2 ring-surface">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div className="rise-in absolute right-0 z-50 mt-2 w-[min(22rem,calc(100vw-2rem))] overflow-hidden rounded-xl border border-border bg-surface shadow-[var(--shadow-raised)]">
          <div className="flex items-center justify-between border-b border-border px-4 py-3">
            <p className="font-display text-sm font-bold">Notifications</p>
            {unread > 0 && (
              <button type="button" className="text-xs font-semibold text-brand" onClick={() => void markAllNotificationsRead()}>
                Mark all read
              </button>
            )}
          </div>
          <ul className="max-h-96 overflow-y-auto">
            {items.length === 0 && <li className="px-4 py-6 text-center text-sm text-muted">You&apos;re all caught up.</li>}
            {items.map((n) => (
              <li key={n.id} className="group relative border-b border-border last:border-0">
                <button
                  type="button"
                  className={cn("flex w-full gap-3 py-3 pl-4 pr-9 text-left transition-colors hover:bg-surface-2", !n.read && "bg-brand-soft/40")}
                  onClick={() => {
                    void markNotificationRead(n.id);
                    setOpen(false);
                    if (n.href) router.push(n.href);
                  }}
                >
                  <span className={cn("mt-1.5 h-2 w-2 shrink-0 rounded-full", n.read ? "bg-transparent" : "bg-brand")} />
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-semibold">{n.title}</span>
                    <span className="block text-xs text-muted">{n.body}</span>
                    <span className="mt-1 block text-[10px] text-muted">{timeAgo(n.createdAt ?? n.at)}</span>
                  </span>
                </button>
                <button
                  type="button"
                  className="absolute right-2 top-2 rounded-md p-1 text-muted opacity-60 hover:bg-surface-2 hover:opacity-100"
                  aria-label={`Remove notification: ${n.title}`}
                  onClick={() => void deleteNotification(n.id)}
                >
                  <X className="h-3 w-3" />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
