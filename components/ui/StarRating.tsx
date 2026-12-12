import { Star } from "lucide-react";
import { cn } from "@/lib/utils";

export function StarRating({ value, max = 5 }: { value: number; max?: number }) {
  return (
    <span className="inline-flex items-center gap-0.5 text-star" aria-label={`${value.toFixed(1)} out of ${max}`}>
      {Array.from({ length: max }).map((_, i) => (
        <Star
          key={i}
          className={cn("h-4 w-4", i < Math.round(value) ? "fill-current" : "fill-transparent text-border-strong")}
        />
      ))}
    </span>
  );
}
