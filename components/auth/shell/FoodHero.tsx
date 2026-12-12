import { Logo } from "@/components/layout/Logo";
import riceAndCurry from "@/public/images/auth/rice-and-curry.jpg";
import chickenKottu from "@/public/images/menu/chicken-kottu.jpg";
import { Bike, Clock3, UtensilsCrossed } from "lucide-react";
import Image from "next/image";
import Link from "next/link";

const HIGHLIGHTS = [
  { icon: UtensilsCrossed, title: "Campus food ordering", text: "Ten canteens, one menu" },
  { icon: Clock3, title: "Quick pickup", text: "Skip the lunch queue" },
  { icon: Bike, title: "Peer-to-peer delivery", text: "Brought by fellow students" },
];

/** Sign-in visual: an overhead Sri Lankan rice and curry, warm and close, under a navy wash. */
export function FoodHero() {
  return (
    <aside className="relative h-[17.5rem] overflow-hidden bg-[#0c1d37] sm:h-[20rem] lg:h-full lg:rounded-[1.75rem]">
      <Image
        src={riceAndCurry}
        alt="A plate of rice and curry with beetroot, chicken curry, vegetables and fresh salad"
        fill
        priority
        sizes="(min-width: 1280px) 55vw, (min-width: 1024px) 52vw, 100vw"
        placeholder="blur"
        className="auth-hero-img object-cover object-[50%_42%] lg:object-[50%_38%]"
      />
      {/* Navy wash: light at the top so the plate glows, deep at the foot so the headline reads. */}
      <div aria-hidden className="absolute inset-0 bg-gradient-to-b from-[#082649]/55 via-[#0c1d37]/10 to-[#0c1d37]/95" />
      <div aria-hidden className="absolute inset-0 bg-[radial-gradient(90%_60%_at_50%_40%,transparent_40%,rgba(8,38,73,0.55)_100%)]" />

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

        {/* A live-order card floats over the plate on large screens: food-tech, not brochure. */}
        <div className="auth-float pointer-events-none absolute right-8 top-[28%] hidden w-64 rounded-2xl border border-white/20 bg-white/12 p-3 text-white shadow-[0_24px_50px_-20px_rgba(0,0,0,0.6)] backdrop-blur-xl xl:right-12 xl:block">
          <div className="flex items-center gap-3">
            <Image src={chickenKottu} alt="" width={52} height={52} className="h-[52px] w-[52px] rounded-xl object-cover" />
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold">Chicken kottu</p>
              <p className="truncate text-xs text-white/70">Green Cafe · Rs. 650</p>
            </div>
          </div>
          <div className="mt-3 flex items-center justify-between text-[11px] font-medium text-white/80">
            <span>Being prepared</span>
            <span className="text-[#e7cd88]">Ready in 8 min</span>
          </div>
          <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-white/15">
            <div className="h-full w-2/3 rounded-full bg-gradient-to-r from-[#3fbf72] to-[#d5b564]" />
          </div>
        </div>

        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-[#e7cd88]">J Eats · Campus dining</p>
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
