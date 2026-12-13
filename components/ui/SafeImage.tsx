"use client";

import { cn } from "@/lib/utils";
import { UtensilsCrossed } from "lucide-react";
import Image, { type ImageProps } from "next/image";
import { useState } from "react";

/**
 * next/image that shows a calm branded placeholder instead of a broken-image icon
 * when the photo cannot be loaded (offline, blocked host, removed file).
 */
export function SafeImage({ className, alt, ...props }: ImageProps) {
  const [failed, setFailed] = useState<string | null>(null);
  const src = typeof props.src === "string" ? props.src : "";
  if (failed !== null && failed === src) {
    return (
      <span
        role={alt ? "img" : undefined}
        aria-label={alt || undefined}
        className="absolute inset-0 grid place-items-center bg-[linear-gradient(140deg,var(--surface-2),var(--surface-3))] text-subtle"
      >
        <UtensilsCrossed aria-hidden className="h-8 w-8 opacity-60" />
      </span>
    );
  }
  return <Image {...props} alt={alt} className={cn(className)} onError={() => setFailed(src)} />;
}
