import { Logo } from "@/components/layout/Logo";
import entrance from "@/public/images/campus/entrance.jpg";
import gardenWalk from "@/public/images/campus/garden-walk.jpg";
import { BadgeCheck, GraduationCap, ShieldCheck } from "lucide-react";
import Image from "next/image";
import Link from "next/link";

const TRUST = [
  { icon: BadgeCheck, text: "Every account is checked against a campus ID or permit" },
  { icon: ShieldCheck, text: "Applications are reviewed by J Eats administrators" },
  { icon: GraduationCap, text: "Built for Japura students, staff, riders and canteens" },
];

/** Registration visual: the campus garden walk, with the main entrance as a postcard. */
export function CampusHero() {
  return (
    <aside className="relative h-[17.5rem] overflow-hidden bg-[#0c1d37] sm:h-[20rem] lg:h-full lg:rounded-[1.75rem]">
      <Image
        src={gardenWalk}
        alt="A brick path through green hedges and a leafy arch on the University of Sri Jayewardenepura campus"
        fill
        priority
        sizes="(min-width: 1280px) 55vw, (min-width: 1024px) 52vw, 100vw"
        placeholder="blur"
        className="auth-hero-img object-cover object-[47%_50%]"
      />
      <div aria-hidden className="absolute inset-0 bg-gradient-to-b from-[#082649]/60 via-[#0c1d37]/20 to-[#0c1d37]/95" />
      <div aria-hidden className="absolute inset-0 bg-[linear-gradient(100deg,rgba(8,38,73,0.55),transparent_60%)]" />

      <div className="relative flex h-full flex-col justify-between p-5 pb-14 text-white sm:p-8 sm:pb-16 lg:p-10 xl:p-12">
        <div className="flex items-center justify-between gap-4">
          <Link href="/" className="w-fit rounded-xl" aria-label="J Eats home">
            <Logo inverted className="[&_span]:text-white" />
          </Link>
          <span className="hidden rounded-full border border-white/20 bg-white/10 px-3 py-1.5 text-xs font-medium text-white/90 backdrop-blur-md sm:inline-flex">
            Gangodawila · Nugegoda
          </span>
        </div>

        {/* Postcard of the main entrance: the university's name on its gate wall. */}
        <figure className="auth-float pointer-events-none absolute right-10 top-[24%] hidden w-60 rotate-[3deg] rounded-2xl bg-white p-2 pb-3 shadow-[0_30px_60px_-24px_rgba(0,0,0,0.7)] xl:block">
          <Image src={entrance} alt="" width={460} height={288} className="h-36 w-full rounded-xl object-cover" />
          <figcaption className="mt-2 px-1 text-[11px] font-semibold text-[#0c1d37]">
            Main entrance
            <span className="block font-normal text-[#4d5b72]">University of Sri Jayewardenepura</span>
          </figcaption>
        </figure>

        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.2em] text-[#e7cd88]">University of Sri Jayewardenepura</p>
          <h2 className="mt-2 max-w-[42rem] text-[1.75rem] font-extrabold leading-[1.05] tracking-[-0.03em] !text-white sm:text-4xl lg:mt-4 lg:text-[3.1rem] xl:text-[3.5rem]">
            Join the campus
            <span className="block bg-gradient-to-r from-[#f1dc9f] via-[#d5b564] to-[#e9c977] bg-clip-text text-transparent">
              dining community.
            </span>
          </h2>
          <p className="mt-4 hidden max-w-md text-[15px] leading-relaxed text-white/78 sm:block lg:text-base">
            One verified account for ordering, delivering or serving food across the Japura campus.
          </p>
          <ul className="mt-8 hidden max-w-lg space-y-2.5 lg:block">
            {TRUST.map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-center gap-3 text-sm text-white/85">
                <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-white/15 bg-white/10 text-[#e7cd88] backdrop-blur-md">
                  <Icon className="h-4 w-4" />
                </span>
                {text}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </aside>
  );
}
