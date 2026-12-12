import { CampusHero } from "@/components/auth/shell/CampusHero";
import { FoodHero } from "@/components/auth/shell/FoodHero";
import { ThemeToggle } from "@/components/theme/ThemeToggle";
import { anyLive } from "@/lib/api/client";
import Link from "next/link";

/**
 * Sign-in and registration frame. Sign-in leads with food photography; registration
 * leads with the University of Sri Jayewardenepura campus. Both share one layout:
 * a photographic panel on the left (a banner on phones) and the form column on the right.
 */
export function AuthShell({
  children,
  variant = "food",
}: {
  children: React.ReactNode;
  variant?: "food" | "campus";
}) {
  return (
    <div className="auth min-h-screen lg:grid lg:grid-cols-[minmax(0,1.08fr)_minmax(0,1fr)] xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
      <div className="relative lg:sticky lg:top-0 lg:h-screen lg:p-4 lg:pr-0">
        {variant === "food" ? <FoodHero /> : <CampusHero />}
      </div>

      <div className="relative z-10 -mt-8 flex min-h-[calc(100vh-15rem)] flex-col rounded-t-[1.75rem] bg-[var(--auth-ivory)] dark:bg-[#0a1326] lg:mt-0 lg:min-h-screen lg:rounded-none">
        <header className="flex items-center justify-end px-5 pt-4 sm:px-10 lg:pt-7">
          <ThemeToggle />
        </header>
        <main id="main" className="mx-auto flex w-full max-w-[34rem] flex-1 flex-col justify-center px-5 pb-10 pt-4 sm:px-8 lg:py-10">
          {children}
        </main>
        <footer className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-5 pb-6 text-xs text-[var(--auth-ink-faint)] sm:px-10">
          <p>© 2026 J Eats · University of Sri Jayewardenepura</p>
          {!anyLive() && <p>Demo mode · accounts, orders and approvals are simulated in this browser.</p>}
          <p className="flex gap-3">
            <span>Privacy</span>
            <span>Terms</span>
            <Link href="/" className="hover:text-[var(--auth-ink)]">Home</Link>
          </p>
        </footer>
      </div>
    </div>
  );
}
