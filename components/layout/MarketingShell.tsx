"use client";

import { AppFooter } from "./AppFooter";
import { CampusBanner } from "./CampusBanner";
import { Logo } from "./Logo";
import { BottomDock } from "./BottomDock";
import { NotificationPopups } from "./NotificationPopups";
import { JoeLauncher } from "@/components/assistant/JoeLauncher";
import { ThemeToggle } from "@/components/theme/ThemeToggle";
import { buttonClass } from "@/components/ui/Button";
import { MARKETING_NAV, WORKSPACE_META } from "@/lib/nav";
import { initialsOf } from "@/components/ui/Avatar";
import { useMounted } from "@/lib/hooks/useMounted";
import { AccountMenu, useSignOut } from "./AccountMenu";
import { useAuthStore } from "@/lib/stores/auth";
import { cartCount, useCartStore } from "@/lib/stores/cart";
import { ROLE_HOME } from "@/lib/rbac";
import { cn } from "@/lib/utils";
import { Menu, ShoppingBag, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useMemo, useState } from "react";

export function MarketingShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const mounted = useMounted();
  const signOut = useSignOut();
  const storedUser = useAuthStore((s) => s.user);
  const user = mounted ? storedUser : null;
  const lines = useCartStore((s) => s.lines);
  const count = useMemo(() => (mounted ? cartCount(lines) : 0), [lines, mounted]);
  const [open, setOpen] = useState(false);

  // Signed-in customers go to their own pages (same header as Pre-Orders and My Orders);
  // other signed-in roles go to their workspace instead of the login page.
  const resolve = (item: (typeof MARKETING_NAV)[number]) => {
    if (!user) return item.href;
    if (user.role === "customer" && "target" in item && item.target) return item.target;
    return item.href === "/login" ? ROLE_HOME[user.role] : item.href;
  };

  return (
    <div className="min-h-screen bg-bg">
      <header className="glass-header sticky top-0 z-40">
        <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-3 px-4 lg:px-6">
          <Link href="/" className="shrink-0" aria-label="J Eats home">
            <Logo compact className="sm:hidden" />
            <Logo className="hidden sm:flex" />
          </Link>
          <nav aria-label="Main" className="hidden items-center gap-1 text-[15px] font-medium lg:flex">
            {MARKETING_NAV.map((item) => {
              const active = pathname === item.href && item.href !== "/login";
              return (
                <Link
                  key={item.label}
                  href={resolve(item)}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "rounded-lg px-3 py-2 transition-colors",
                    active ? "font-semibold text-brand" : "text-text/80 hover:text-brand",
                  )}
                >
                  {item.label}
                  <span aria-hidden className={cn("mx-auto mt-1 block h-[2px] rounded-full", active ? "w-full bg-brand" : "w-0")} />
                </Link>
              );
            })}
          </nav>
          <div className="flex items-center gap-2">
            <ThemeToggle className="hidden sm:inline-flex" />
            <Link
              href={user ? "/customer/pre-orders" : "/login"}
              className="relative inline-flex h-9 w-9 items-center justify-center rounded-full border border-border bg-surface text-muted transition-colors hover:border-border-strong hover:text-text"
              aria-label={`Cart${count ? ` (${count} items)` : ""}`}
            >
              <ShoppingBag className="h-4 w-4" />
              {count > 0 && (
                <span className="num absolute -right-1.5 -top-1.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-brand px-1 text-[10px] font-bold text-on-brand ring-2 ring-surface">
                  {count}
                </span>
              )}
            </Link>
            {/* Signed in: the same account button as every workspace page (avatar, name, account type).
                Wait for the persisted session to load so the header doesn't flash "Login". */}
            {!mounted ? (
              <span aria-hidden className="h-9 w-9 rounded-full border border-border bg-surface sm:w-36" />
            ) : user ? (
              <AccountMenu
                initials={initialsOf(user.name, WORKSPACE_META[user.role].crumb[0])}
                avatarUrl={user.avatarUrl}
                name={user.name}
                account={WORKSPACE_META[user.role].account}
                profileHref={`/${user.role}/profile`}
                onSignOut={() => void signOut()}
              />
            ) : (
              <Link href="/login" className={buttonClass({ size: "sm" })}>
                Login
              </Link>
            )}
            <button
              className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-border bg-surface lg:hidden"
              onClick={() => setOpen((v) => !v)}
              aria-label="Menu"
              aria-expanded={open}
            >
              {open ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
          </div>
        </div>
        {open && (
          <nav aria-label="Main" className="rise-in flex flex-col gap-0.5 border-t border-border px-4 py-3 lg:hidden">
            {MARKETING_NAV.map((item) => (
              <Link
                key={item.label}
                href={resolve(item)}
                onClick={() => setOpen(false)}
                className="rounded-lg px-3 py-2.5 text-sm font-medium hover:bg-surface-2"
              >
                {item.label}
              </Link>
            ))}
            <div className="mt-2 flex items-center justify-between border-t border-border px-3 pt-3 text-sm text-muted">
              Theme
              <ThemeToggle />
            </div>
          </nav>
        )}
      </header>
      <CampusBanner />
      <main id="main" className="relative z-10">
        {children}
        {/* Inside main: the bars float over the page and come to rest just above the footer, never on it. */}
        <BottomDock />
      </main>
      <AppFooter />
      {user && <NotificationPopups />}
      {user?.role === "customer" && <JoeLauncher />}
    </div>
  );
}
