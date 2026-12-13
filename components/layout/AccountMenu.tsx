"use client";

import { Avatar } from "@/components/ui/Avatar";
import { logoutRemote } from "@/lib/api/auth";
import { disablePush } from "@/lib/push";
import { useAuthStore } from "@/lib/stores/auth";
import { useCartStore } from "@/lib/stores/cart";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

/** Sign out everywhere: this phone stops getting alerts, and the cart (kept across pages) ends with the session. */
export function useSignOut() {
  const router = useRouter();
  const logout = useAuthStore((s) => s.logout);
  const clearCart = useCartStore((s) => s.clear);
  return async function signOut() {
    await disablePush();
    await logoutRemote();
    logout();
    clearCart();
    router.push("/login");
  };
}

/** The signed-in person's avatar, name and account type, with a menu (Profile, Help, Sign out). Used by every header. */
export function AccountMenu({
  initials,
  avatarUrl,
  name,
  account,
  profileHref,
  onSignOut,
}: {
  initials: string;
  avatarUrl?: string;
  name: string;
  account: string;
  profileHref?: string;
  onSignOut: () => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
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
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label={`Account: ${name ? `${name} · ` : ""}${account}`}
        className="flex h-9 items-center gap-2 rounded-full border border-border bg-surface pl-1 pr-1 transition-colors hover:border-border-strong sm:pr-3"
      >
        <Avatar
          src={avatarUrl}
          name={name}
          fallback={initials}
          className="h-7 w-7 text-[11px] dark:bg-blue-soft dark:text-blue"
        />
        <span className="hidden max-w-[11rem] text-left leading-tight sm:block">
          <span className="block truncate text-xs font-semibold">{name || account}</span>
          {name && <span className="block truncate text-[10px] text-muted">{account}</span>}
        </span>
      </button>
      {open && (
        <div role="menu" className="rise-in absolute right-0 z-50 mt-2 w-56 overflow-hidden rounded-xl border border-border bg-surface py-1 shadow-[var(--shadow-raised)]">
          <div className="flex items-center gap-3 border-b border-border px-4 py-3">
            <Avatar src={avatarUrl} name={name} fallback={initials} className="h-10 w-10 text-sm dark:bg-blue-soft dark:text-blue" />
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold">{name || account}</p>
              <p className="truncate text-xs text-muted">{account}</p>
            </div>
          </div>
          {profileHref && (
            <Link role="menuitem" href={profileHref} onClick={() => setOpen(false)} className="block px-4 py-2 text-sm hover:bg-surface-2">
              Profile & settings
            </Link>
          )}
          <a role="menuitem" href="mailto:hello@jeats.lk" className="block px-4 py-2 text-sm hover:bg-surface-2">
            Help & support
          </a>
          <button role="menuitem" type="button" onClick={onSignOut} className="block w-full px-4 py-2 text-left text-sm text-danger hover:bg-surface-2">
            Sign out
          </button>
        </div>
      )}
    </div>
  );
}
