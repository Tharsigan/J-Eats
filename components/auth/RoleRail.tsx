"use client";

import { AUTH_ROLES } from "@/components/auth/roles";
import { cn } from "@/lib/utils";
import Link from "next/link";
import { usePathname } from "next/navigation";

/**
 * Compact role switch above each sign-in form. It lives in the login layout, so the
 * thumb slides from one role to the next instead of the page jumping.
 */
export function RoleRail() {
  const pathname = usePathname();
  const index = AUTH_ROLES.findIndex((r) => pathname?.startsWith(r.loginHref));
  if (index < 0) return null;
  return (
    <nav aria-label="Sign in as" className="auth-enter mb-7">
      <div className="role-rail" style={{ ["--i" as string]: index }}>
        <span aria-hidden className="role-rail-thumb" />
        {AUTH_ROLES.map((role, i) => {
          const Icon = role.icon;
          const active = i === index;
          return (
            <Link
              key={role.key}
              href={role.loginHref}
              aria-current={active ? "page" : undefined}
              data-tone={role.key}
              className={cn(
                "relative z-10 flex h-11 items-center justify-center gap-1.5 rounded-xl px-1 text-[12.5px] font-semibold transition-colors duration-200 sm:text-[13px]",
                active ? "text-[var(--auth-ink)]" : "text-[var(--auth-ink-faint)] hover:text-[var(--auth-ink)]",
              )}
            >
              <Icon className={cn("h-4 w-4 shrink-0 transition-colors", active && "text-[var(--tone)]")} />
              <span className="truncate">{role.short}</span>
            </Link>
          );
        })}
      </div>
    </nav>
  );
}
