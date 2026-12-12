import { Logo } from "./Logo";
import { ThemeToggle } from "@/components/theme/ThemeToggle";
import Image from "next/image";
import Link from "next/link";
import nameWall from "@/public/images/campus/name-wall.jpg";

/**
 * Sign-in and registration frame. The university's trilingual name wall sits on
 * the left on large screens, so every account starts at the campus itself.
 */
export function AuthShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen bg-bg lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <aside className="relative hidden overflow-hidden bg-navy lg:sticky lg:top-0 lg:block lg:h-screen">
        <div className="absolute inset-x-0 top-0 h-[62%]">
        <Image
          src={nameWall}
          alt="The University of Sri Jayewardenepura name wall in Sinhala, Tamil and English, under golden shower blossoms"
          fill
          priority
          sizes="42vw"
          placeholder="blur"
          className="object-cover object-[50%_45%]"
        />
        <div aria-hidden className="absolute inset-0 bg-gradient-to-b from-navy/70 via-transparent to-navy" />
        </div>
        <div className="relative flex h-full flex-col justify-between p-10 text-white">
          <Link href="/" className="w-fit" aria-label="J Eats home">
            <Logo inverted />
          </Link>
          <div>
            <p className="eyebrow !text-[#8fe3a8]">University of Sri Jayewardenepura</p>
            <h2 className="mt-3 max-w-md text-4xl font-bold leading-[1.1] text-white">Your campus, served fresh.</h2>
            <p className="mt-4 max-w-sm text-[15px] leading-relaxed text-white/75">
              A proper lunch. A quick pickup. A little help from your campus community.
            </p>
            <ul className="mt-6 flex flex-wrap gap-2 text-xs font-medium">
              <li className="rounded-md border border-white/20 bg-white/10 px-2.5 py-1">Campus pickup</li>
              <li className="rounded-md border border-white/20 bg-white/10 px-2.5 py-1">Peer-to-peer delivery</li>
              <li className="rounded-md border border-white/20 bg-white/10 px-2.5 py-1">Pre-orders</li>
            </ul>
          </div>
        </div>
      </aside>

      <div className="flex min-h-screen flex-col">
        <header className="flex items-center justify-between px-4 py-4 sm:px-8">
          <Link href="/" className="flex items-center gap-3 lg:invisible" aria-label="J Eats home">
            <Logo />
          </Link>
          <ThemeToggle />
        </header>
        <main id="main" className="mx-auto w-full max-w-2xl flex-1 px-4 pb-12 pt-2 sm:px-8 lg:pt-8">
          {children}
        </main>
        <footer className="flex flex-wrap items-center justify-between gap-2 px-4 pb-6 text-xs text-muted sm:px-8">
          <p>© 2026 J Eats · Privacy · Terms</p>
          <p>Demo mode · accounts, orders and approvals are simulated in this browser.</p>
        </footer>
      </div>
    </div>
  );
}
