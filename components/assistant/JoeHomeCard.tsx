"use client";

import { JoeMascot } from "./JoeMascot";
import { joeAvailable } from "@/lib/api/assistant";
import { useJoeStore } from "@/lib/stores/assistant";
import { useAuthStore } from "@/lib/stores/auth";
import { useMounted } from "@/lib/hooks/useMounted";
import { Bell, Search, Zap } from "lucide-react";
import { usePathname } from "next/navigation";

/**
 * Joe on the customer's Home page: the mascot, a hello, and three questions that
 * open the chat and ask them (the same chat and API as the Joe button; nothing
 * is fetched here). Shown only to a signed-in customer while Joe is on.
 */
const ASKS = [
  { icon: Search, label: "Find your favourite food", ask: "Recommend something good to eat right now" },
  { icon: Zap, label: "Place an order fast", ask: "Help me place an order" },
  { icon: Bell, label: "Track my order", ask: "Track my latest order" },
];

export function JoeHomeCard() {
  const mounted = useMounted();
  const user = useAuthStore((s) => s.user);
  const status = useJoeStore((s) => s.status);
  const openAndAsk = useJoeStore((s) => s.openAndAsk);
  const pathname = usePathname();
  if (!mounted || user?.role !== "customer" || !joeAvailable() || !status?.enabled) return null;
  const first = user.name?.split(" ")[0];
  return (
    <section
      aria-labelledby="meet-joe"
      className="relative mb-10 overflow-hidden rounded-3xl bg-gradient-to-br from-[#0b3d91] via-[#1554c0] to-[#0f7a4a] text-white shadow-[var(--shadow-raised)]"
    >
      <div aria-hidden className="pointer-events-none absolute -right-16 -top-24 h-72 w-72 rounded-full border-[10px] border-[#7ed957]/25" />
      <div className="relative flex flex-col items-center gap-4 px-5 pt-5 sm:flex-row sm:items-end sm:gap-6 sm:px-8 sm:pt-6">
        <JoeMascot state="welcome" variant="full" size={190} className="order-2 -mb-1 sm:order-1" />
        <div className="order-1 w-full pb-1 sm:order-2 sm:pb-7">
          <p className="text-xs font-bold uppercase tracking-[0.14em] text-[#9ff0b4]">Your AI food assistant</p>
          <h2 id="meet-joe" className="mt-1 font-display text-2xl font-extrabold !text-white sm:text-3xl">
            Hi{first ? ` ${first}` : ""}! I&apos;m Joe.
          </h2>
          <p className="mt-1 max-w-md text-sm text-white/85">
            Ask me what to eat, and I&apos;ll get your order ready. Nothing is ordered until you press Confirm.
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            {ASKS.map(({ icon: Icon, label, ask }) => (
              <button
                key={label}
                type="button"
                onClick={() => openAndAsk(ask, pathname || "/")}
                className="inline-flex items-center gap-2 rounded-full border border-white/25 bg-white/10 px-3.5 py-2 text-sm font-semibold backdrop-blur transition hover:bg-white/20"
              >
                <Icon aria-hidden className="h-4 w-4 text-[#9ff0b4]" />
                {label}
              </button>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
