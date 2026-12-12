import { CircleCheck, MapPin } from "lucide-react";

/** Soft green strip under the public header: where J Eats delivers. */
export function CampusBanner() {
  return (
    <div className="border-b border-border bg-campus">
      <div className="mx-auto flex h-10 max-w-7xl items-center justify-center gap-3 px-4 text-[13px] text-text lg:px-6">
        <p className="inline-flex min-w-0 items-center gap-1.5">
          <MapPin aria-hidden className="h-4 w-4 shrink-0 text-brand" />
          <span className="truncate">
            Delivering at <strong className="font-semibold">University of Sri Jayewardenepura</strong>
          </span>
        </p>
        <span aria-hidden className="hidden h-4 w-px bg-border-strong sm:block" />
        <p className="hidden items-center gap-1.5 sm:inline-flex">
          <CircleCheck aria-hidden className="h-4 w-4 fill-brand text-surface" />
          Pickup available
        </p>
      </div>
    </div>
  );
}
