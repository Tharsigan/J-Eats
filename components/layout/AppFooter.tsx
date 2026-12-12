import { Logo } from "@/components/layout/Logo";
import Link from "next/link";

export function AppFooter() {
  return (
    <footer className="mt-20 bg-navy text-on-navy dark:border-t dark:border-border">
      <div className="mx-auto grid max-w-7xl gap-10 px-4 py-14 sm:grid-cols-2 lg:grid-cols-[1.4fr_1fr_1fr] lg:px-6">
        <div>
          <Logo inverted />
          <p className="mt-4 max-w-xs text-sm leading-relaxed text-white/65">
            Big cravings. Small breaks. Your campus, served fresh by the cafeterias and students of Sri Jayewardenepura.
          </p>
        </div>
        <div>
          <p className="font-display text-sm font-bold">Explore J Eats</p>
          <ul className="mt-4 space-y-2.5 text-sm text-white/65">
            <li>
              <Link href="/explore" className="transition-colors hover:text-white">Explore Food</Link>
            </li>
            <li>
              <Link href="/login" className="transition-colors hover:text-white">My Orders</Link>
            </li>
            <li>
              <Link href="/customer/stalls" className="transition-colors hover:text-white">Campus Events</Link>
            </li>
            <li>
              <Link href="/register" className="transition-colors hover:text-white">Join as a rider or cafeteria</Link>
            </li>
          </ul>
        </div>
        <div>
          <p className="font-display text-sm font-bold">Let&apos;s talk</p>
          <ul className="mt-4 space-y-2.5 text-sm text-white/65">
            <li>
              <a href="mailto:hello@jeats.lk" className="transition-colors hover:text-white">hello@jeats.lk</a>
            </li>
            <li>+94 11 280 1234</li>
            <li>Gangodawila, Nugegoda, Sri Lanka</li>
          </ul>
        </div>
      </div>
      <div className="border-t border-white/10">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2 px-4 py-5 text-xs text-white/50 lg:px-6">
          <p>© 2026 J Eats. Made for campus life.</p>
          <p>Privacy policy · Terms & conditions</p>
        </div>
      </div>
    </footer>
  );
}
