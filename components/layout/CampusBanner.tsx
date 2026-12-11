import { MapPin } from "lucide-react";

/** Thin navy strip above the public header: where J Eats delivers. */
export function CampusBanner() {
  return (
    <div className="bg-navy text-on-navy">
      <div className="mx-auto flex h-9 max-w-7xl items-center justify-between gap-3 px-4 text-[13px] lg:px-6">
        <p className="inline-flex min-w-0 items-center gap-2">
          <MapPin aria-hidden className="h-3.5 w-3.5 shrink-0 text-[#6fd68f]" />
          <span className="truncate">
            <span className="text-white/65">Deliver to</span> <strong className="font-semibold">University of Sri Jayewardenepura</strong>
            <span className="ml-2 hidden text-white/65 sm:inline">· Pickup available</span>
          </span>
        </p>
        <p className="hidden text-xs text-white/65 md:block">Good food. Right on campus.</p>
      </div>
    </div>
  );
}
