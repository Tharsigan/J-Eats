import { Logo } from "@/components/layout/Logo";
import grilledChicken from "@/public/images/auth/grilled-chicken.jpg";
import { Bike, Clock3, UtensilsCrossed } from "lucide-react";
import Image from "next/image";
import Link from "next/link";

const HIGHLIGHTS = [
  { icon: UtensilsCrossed, title: "Campus food ordering", text: "Every canteen, one app" },
  { icon: Clock3, title: "Quick pickup", text: "Skip the lunch queue" },
  { icon: Bike, title: "Peer-to-peer delivery", text: "Brought by fellow students" },
];

/** Sign-in visual: an overhead Sri Lankan rice and curry, warm and close, under a navy wash. */
export function FoodHero() {
  return (
    <aside className="relative h-[17.5rem] overflow-hidden bg-[#0c1d37] sm:h-[20rem] lg:h-full lg:rounded-[1.75rem]">
      {/* The photo is landscape, so on large screens it fills the top of the panel and fades into navy. */}
      <div className="absolute inset-0 lg:bottom-auto lg:h-[62%]">
        <Image
          src={grilledChicken}
          alt="Grilled chicken with roasted peppers, tomatoes and rosemary on a white plate"
          fill
          priority
          sizes="(min-width: 1280px) 55vw, (min-width: 1024px) 52vw, 100vw"
          placeholder="blur"
          className="auth-hero-img object-cover object-[50%_45%]"
        />
        <div aria-hidden className="absolute inset-0 -bottom-0.5 bg-gradient-to-b from-[#082649]/50 via-[#0c1d37]/10 to-[#0c1d37]/90 lg:via-transparent lg:to-[#0c1d37]" />
      </div>
      <div aria-hidden className="absolute inset-x-0 bottom-0 hidden h-[45%] bg-[radial-gradient(80%_60%_at_20%_100%,rgba(33,139,80,0.18),transparent_70%)] lg:block" />

      <div className="relative flex h-full flex-col justify-between p-5 pb-14 text-white sm:p-8 sm:pb-16 lg:p-10 xl:p-12">
        <div className="flex items-center justify-between gap-4">
          <Link href="/" className="w-fit rounded-xl" aria-label="J Eats home">
            <Logo inverted className="[&_span]:text-white" />
          </Link>
          <span className="hidden items-center gap-2 rounded-full border border-white/20 bg-white/10 px-3 py-1.5 text-xs font-medium text-white/90 backdrop-blur-md sm:inline-flex">
            <span className="relative flex h-2 w-2">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#4fd085] opacity-60" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-[#4fd085]" />
            </span>
            Canteens serving now
          </span>
        </div>

        <div>
          <p className="hidden text-[11px] font-semibold uppercase tracking-[0.2em] text-[#e7cd88] sm:block">J Eats · Campus dining</p>
          <h2 className="mt-2 max-w-[42rem] text-[1.75rem] font-extrabold leading-[1.05] tracking-[-0.03em] !text-white sm:text-4xl lg:mt-4 lg:text-[2.9rem] xl:text-[3.2rem] 2xl:text-[3.6rem]">
            Good Food.
            <span className="block bg-gradient-to-r from-[#f1dc9f] via-[#d5b564] to-[#e9c977] bg-clip-text text-transparent">
              Great Campus Moments.
            </span>
          </h2>
          <p className="mt-4 hidden max-w-md text-[15px] leading-relaxed text-white/78 sm:block lg:text-base">
            Discover delicious meals, order from your favourite campus cafeterias and get them delivered right to you.
          </p>
          <ul className="mt-8 hidden gap-2 lg:grid lg:grid-cols-3">
            {HIGHLIGHTS.map(({ icon: Icon, title, text }) => (
              <li key={title} className="rounded-2xl border border-white/12 bg-white/[0.07] p-3.5 backdrop-blur-md">
                <span className="grid h-8 w-8 place-items-center rounded-lg bg-white/12 text-[#e7cd88]">
                  <Icon className="h-4 w-4" />
                </span>
                <p className="mt-2.5 text-[13px] font-semibold leading-tight">{title}</p>
                <p className="mt-0.5 text-xs text-white/60">{text}</p>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </aside>
  );
}
