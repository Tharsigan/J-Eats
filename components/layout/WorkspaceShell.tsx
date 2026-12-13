"use client";

import { Logo } from "./Logo";
import { CampusBanner } from "./CampusBanner";
import { JoeLauncher } from "@/components/assistant/JoeLauncher";
import { NotificationBell } from "./NotificationBell";
import { NotificationPopups } from "./NotificationPopups";
import { PushPrompt } from "./PushPrompt";
import { BottomDock } from "./BottomDock";
import { disablePush } from "@/lib/push";
import { ThemeToggle } from "@/components/theme/ThemeToggle";
import { Avatar, initialsOf } from "@/components/ui/Avatar";
import { logoutRemote } from "@/lib/api/auth";
import { anyLive } from "@/lib/api/client";
import { NAV, WORKSPACE_META, type NavItem } from "@/lib/nav";
import { useAuthStore } from "@/lib/stores/auth";
import { cartCount, useCartStore } from "@/lib/stores/cart";
import type { Role } from "@/lib/types";
import { cn } from "@/lib/utils";
import { CircleHelp, LogOut, Menu, MoreHorizontal, ShoppingBag, X } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useMounted } from "@/lib/hooks/useMounted";
import { useEffect, useRef, useState } from "react";

/**
 * One shell, two layouts:
 *  - customer and rider: a top bar with a section row on larger screens and a
 *    thumb-reach tab bar on phones (they are mostly on the move);
 *  - cafeteria and admin: a deep navy sidebar grouped by task, for long working
 *    sessions on a laptop or counter screen.
 */
export function WorkspaceShell({ role, children }: { role: Role; children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const logout = useAuthStore((s) => s.logout);
  const user = useAuthStore((s) => s.user);
  const lines = useCartStore((s) => s.lines);
  const clearCart = useCartStore((s) => s.clear);
  const items = NAV[role];
  const meta = WORKSPACE_META[role];
  const [open, setOpen] = useState(false);
  // Persisted stores hydrate on the client; avoid a server/client mismatch for user-specific bits.
  const mounted = useMounted();
  const count = mounted ? cartCount(lines) : 0;
  const layout = role === "customer" || role === "courier" ? "top" : "sidebar";
  // The customer logo goes to the public Home page ("/"), like every other J Eats logo.
  const logoHref = role === "customer" ? "/" : `/${role}`;
  const logoLabel = role === "customer" ? "J Eats home" : `J Eats ${meta.crumb} home`;

  // Close the phone menu whenever the route changes.
  const [lastPath, setLastPath] = useState(pathname);
  if (lastPath !== pathname) {
    setLastPath(pathname);
    setOpen(false);
  }

  async function signOut() {
    // This phone stops getting alerts, and the cart (kept across pages) ends with the session.
    await disablePush();
    await logoutRemote();
    logout();
    clearCart();
    router.push("/login");
  }

  function isActive(href: string) {
    if (href.includes("#")) return false;
    if (href === `/${role}`) return pathname === href;
    return pathname === href || pathname.startsWith(`${href}/`);
  }

  const currentLabel = items.find((i) => isActive(i.href))?.label;
  const name = mounted && user ? user.name : "";
  const initials = initialsOf(name, meta.crumb[0]);
  const avatarUrl = mounted ? user?.avatarUrl : undefined;

  const actions = (
    <div className="flex items-center gap-1.5 sm:gap-2">
      <ThemeToggle className="hidden sm:inline-flex" />
      {role === "customer" && (
        <Link
          href="/customer/pre-orders"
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
      )}
      {mounted && <NotificationBell />}
      <AccountMenu
        initials={initials}
        avatarUrl={avatarUrl}
        name={name}
        account={meta.account}
        profileHref={`/${role}/profile`}
        onSignOut={() => void signOut()}
      />
    </div>
  );

  const statusNote = anyLive()
    ? "Order, cook and deliver across the University of Sri Jayewardenepura."
    : "Demo workspace. No live services are connected.";

  if (layout === "top") {
    const tabs = items.filter((i) => i.tab);
    const customer = role === "customer";
    return (
      <div data-role={role} className="ws min-h-screen bg-bg pb-[calc(4.25rem+env(safe-area-inset-bottom))] md:pb-0">
        <header className="glass-header sticky top-0 z-40">
          <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-3 px-4 lg:px-6">
            <Link href={logoHref} className="flex min-w-0 shrink-0 items-center gap-2.5" aria-label={logoLabel}>
              <Logo compact />
              <span className="hidden min-w-0 leading-tight sm:block">
                <span className="flex items-center gap-2 font-display text-lg font-extrabold leading-tight text-navy dark:text-text">
                  J-Eats
                  <span className="rounded-full bg-[var(--role-soft)] px-2 py-0.5 font-sans text-[10px] font-bold uppercase tracking-[0.1em] text-[var(--role)]">
                    {meta.crumb}
                  </span>
                </span>
                <span className="block truncate text-xs text-muted">University of Sri Jayewardenepura</span>
              </span>
            </Link>
            {actions}
          </div>
          <nav aria-label={meta.workspace} className={cn("mx-auto hidden max-w-7xl overflow-x-auto md:block", customer ? "px-2 lg:px-4" : "px-4 pb-3 lg:px-6")}>
            <ul className={cn("flex", customer ? "-mb-px gap-1" : "pill-tabs w-max flex-nowrap")}>
              {items.map((item) => (
                <li key={item.href}>
                  <TopLink item={item} active={isActive(item.href)} variant={customer ? "underline" : "pill"} />
                </li>
              ))}
            </ul>
          </nav>
        </header>
        {role === "customer" && <CampusBanner />}
        {mounted && <PushPrompt role={role} />}

        <main id="main" className="mx-auto w-full max-w-7xl px-4 py-6 lg:px-6 lg:py-8">
          {children}
          {/* Inside main, so the bars stop at the end of the page instead of leaving a blank gap below it. */}
          {role === "customer" && <BottomDock aboveTabBar />}
        </main>

        {/* Phone tab bar */}
        <nav
          aria-label={`${meta.workspace} tabs`}
          className="glass-header fixed inset-x-0 bottom-0 z-40 border-t border-b-0 pb-[env(safe-area-inset-bottom)] md:hidden"
        >
          <ul className="grid grid-cols-5">
            {tabs.map((item) => {
              const Icon = item.icon;
              const active = isActive(item.href);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    aria-label={item.label}
                    className={cn(
                      "flex h-[4.25rem] flex-col items-center justify-center gap-1 text-[11px] font-medium transition-colors",
                      active ? "font-semibold text-brand" : "text-muted",
                    )}
                  >
                    <span className={cn("grid h-7 w-12 place-items-center rounded-full transition-colors", active && "bg-brand-soft")}>
                      <Icon className="h-[18px] w-[18px]" />
                    </span>
                    {item.short ?? item.label}
                  </Link>
                </li>
              );
            })}
            <li>
              <button
                type="button"
                onClick={() => setOpen(true)}
                aria-expanded={open}
                className="flex h-[4.25rem] w-full flex-col items-center justify-center gap-1 text-[11px] font-medium text-muted"
              >
                <span className="grid h-7 w-12 place-items-center rounded-full">
                  <MoreHorizontal className="h-[18px] w-[18px]" />
                </span>
                More
              </button>
            </li>
          </ul>
        </nav>

        {open && (
          <Sheet onClose={() => setOpen(false)} title={meta.workspace}>
            <SideLinks items={items} isActive={isActive} tone="light" />
            <SheetFooter note={statusNote} onSignOut={() => void signOut()} />
          </Sheet>
        )}
        {mounted && <NotificationPopups />}
        {mounted && <JoeLauncher />}
      </div>
    );
  }

  // Sidebar layout (cafeteria, admin). Admin runs on a deep navy rail, the cafeteria on warm paper.
  const navy = role === "admin";
  const sidebar = (
    <div className={cn("flex h-full flex-col", navy && "bg-navy text-on-navy")}>
      <Link href={`/${role}`} className="flex items-center gap-3 px-5 pb-5 pt-5" aria-label={`J Eats ${meta.crumb} home`}>
        <Logo compact inverted={navy} />
        <span className="min-w-0 leading-tight">
          <span className={cn("block font-display text-lg font-extrabold", navy ? "text-white" : "text-navy dark:text-text")}>J-Eats</span>
          <span className={cn("block truncate text-[11px] font-semibold uppercase tracking-[0.12em]", navy ? "text-[#8fe3a8]" : "text-[var(--role)]")}>
            {meta.crumb} console
          </span>
        </span>
      </Link>
      <div className="flex-1 overflow-y-auto px-3 pb-4">
        <SideLinks items={items} isActive={isActive} tone={navy ? "navy" : "light"} />
      </div>
      <div className={cn("mx-3 mb-3 rounded-xl border p-3 text-xs", navy ? "border-white/10 bg-white/[0.04] text-white/60" : "border-border bg-surface text-muted")}>
        <p className="flex items-start gap-2 leading-relaxed">
          <span aria-hidden className={cn("mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full", anyLive() ? "bg-[#45c46c]" : "bg-warn")} />
          {statusNote}
        </p>
        <div className={cn("mt-3 flex items-center justify-between gap-3 border-t pt-3", navy ? "border-white/10" : "border-border")}>
          <a href="mailto:hello@jeats.lk" className={cn("inline-flex items-center gap-1.5", navy ? "hover:text-white" : "hover:text-text")}>
            <CircleHelp className="h-3.5 w-3.5" /> Help
          </a>
          <button type="button" className={cn("inline-flex items-center gap-1.5", navy ? "hover:text-white" : "hover:text-text")} onClick={() => void signOut()}>
            <LogOut className="h-3.5 w-3.5" /> Sign out
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div data-role={role} className="ws min-h-screen bg-bg lg:grid lg:grid-cols-[16rem_minmax(0,1fr)]">
      <aside className={cn("hidden lg:sticky lg:top-0 lg:block lg:h-screen", navy ? "bg-navy" : "border-r border-border bg-bg-elevated")}>
        {sidebar}
      </aside>
      <div className="min-w-0">
        <header className="glass-header sticky top-0 z-40">
          <div className="flex h-16 items-center justify-between gap-3 px-4 lg:px-8">
            <div className="flex min-w-0 items-center gap-3">
              <button
                className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-border bg-surface lg:hidden"
                onClick={() => setOpen(true)}
                aria-label="Open menu"
                aria-expanded={open}
              >
                <Menu className="h-4 w-4" />
              </button>
              <Link href={`/${role}`} className="lg:hidden" aria-label={`J Eats ${meta.crumb} home`}>
                <Logo compact />
              </Link>
              <span className="hidden min-w-0 leading-tight sm:block">
                <span className="block truncate text-sm font-semibold">{currentLabel ?? meta.workspace}</span>
                <span className="block truncate text-xs text-muted">{meta.subtitle}</span>
              </span>
            </div>
            {actions}
          </div>
        </header>
        <main id="main" className="mx-auto w-full max-w-[90rem] px-4 py-6 lg:px-8 lg:py-8">
          {children}
        </main>
      </div>
      {open && (
        <Sheet onClose={() => setOpen(false)} title={meta.workspace} side="left" navy={navy}>
          {sidebar}
        </Sheet>
      )}
      {mounted && <NotificationPopups />}
      {mounted && <JoeLauncher />}
    </div>
  );
}

function TopLink({ item, active, variant }: { item: NavItem; active: boolean; variant: "underline" | "pill" }) {
  const Icon = item.icon;
  if (variant === "pill") {
    return (
      <Link href={item.href} aria-current={active ? "page" : undefined} className="pill-tab">
        <Icon aria-hidden className={cn("h-4 w-4", active ? "text-[var(--role)]" : "text-subtle")} />
        {item.label}
      </Link>
    );
  }
  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "relative inline-flex h-11 items-center gap-2 whitespace-nowrap rounded-t-md px-3 text-sm font-medium transition-colors",
        "after:absolute after:inset-x-3 after:bottom-0 after:h-[2px] after:rounded-full after:transition-colors",
        active ? "font-semibold text-brand after:bg-brand" : "text-text/80 after:bg-transparent hover:text-brand",
      )}
    >
      <Icon className={cn("h-4 w-4", active ? "text-brand" : "text-muted")} />
      {item.label}
    </Link>
  );
}

function SideLinks({
  items,
  isActive,
  tone,
}: {
  items: NavItem[];
  isActive: (href: string) => boolean;
  tone: "navy" | "light";
}) {
  const groups: { name: string; items: NavItem[] }[] = [];
  for (const item of items) {
    const name = item.group ?? "";
    const last = groups[groups.length - 1];
    if (last && last.name === name) last.items.push(item);
    else groups.push({ name, items: [item] });
  }
  return (
    <nav className="flex flex-col gap-4">
      {groups.map((g) => (
        <div key={g.name || "main"}>
          {g.name && (
            <p
              className={cn(
                "px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-[0.14em]",
                tone === "navy" ? "text-white/40" : "text-subtle",
              )}
            >
              {g.name}
            </p>
          )}
          <ul className="flex flex-col gap-0.5">
            {g.items.map((item) => {
              const Icon = item.icon;
              const active = isActive(item.href);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "relative flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors",
                      tone === "navy"
                        ? active
                          ? "bg-white/[0.08] text-white before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:rounded-r-full before:bg-[#6fd68f]"
                          : "text-white/65 hover:bg-white/[0.05] hover:text-white"
                        : active
                          ? "bg-surface font-semibold text-navy shadow-[var(--shadow)] ring-1 ring-border before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:rounded-r-full before:bg-[var(--role)] dark:text-text"
                          : "text-text/75 hover:bg-surface-2 hover:text-text",
                    )}
                  >
                    <Icon
                      className={cn(
                        "h-4 w-4 shrink-0",
                        tone === "navy" ? (active ? "text-[#6fd68f]" : "text-white/50") : active ? "text-[var(--role)]" : "text-subtle",
                      )}
                    />
                    {item.label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function Sheet({
  children,
  onClose,
  title,
  side = "bottom",
  navy = false,
}: {
  children: React.ReactNode;
  onClose: () => void;
  title: string;
  side?: "bottom" | "left";
  navy?: boolean;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label={title}>
      <button type="button" aria-label="Close menu" className="absolute inset-0 bg-[#07101f]/50" onClick={onClose} />
      <div
        className={cn(
          "rise-in absolute overflow-y-auto shadow-[var(--shadow-raised)]",
          side === "bottom"
            ? "inset-x-0 bottom-0 max-h-[85vh] rounded-t-2xl border-t border-border bg-surface px-3 pb-[calc(1rem+env(safe-area-inset-bottom))] pt-3"
            : cn("inset-y-0 left-0 w-[17rem]", navy ? "bg-navy" : "bg-bg-elevated"),
        )}
      >
        {side === "bottom" && (
          <div className="mb-3 flex items-center justify-between px-3">
            <p className="font-display text-sm font-bold">{title}</p>
            <button type="button" onClick={onClose} aria-label="Close menu" className="rounded-lg p-2 text-muted hover:bg-surface-2">
              <X className="h-4 w-4" />
            </button>
          </div>
        )}
        {children}
      </div>
    </div>
  );
}

function SheetFooter({ note, onSignOut }: { note: string; onSignOut: () => void }) {
  return (
    <div className="mt-4 border-t border-border px-3 pt-4 text-sm">
      <div className="flex items-center justify-between">
        <span className="text-muted">Theme</span>
        <ThemeToggle />
      </div>
      <p className="mt-4 text-xs text-muted">{note}</p>
      <div className="mt-3 flex items-center gap-5">
        <a href="mailto:hello@jeats.lk" className="inline-flex items-center gap-1.5 text-muted hover:text-text">
          <CircleHelp className="h-4 w-4" /> Help & support
        </a>
        <button type="button" className="inline-flex items-center gap-1.5 text-muted hover:text-text" onClick={onSignOut}>
          <LogOut className="h-4 w-4" /> Sign out
        </button>
      </div>
    </div>
  );
}

function AccountMenu({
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
