"use client";

import { cn } from "@/lib/utils";
import { useState } from "react";

/** First letters of the first two words, e.g. "Mira Perera" -> "MP". */
export function initialsOf(name: string | undefined | null, fallback = "") {
  return (
    (name ?? "")
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((w) => w[0]?.toUpperCase())
      .join("") || fallback
  );
}

/**
 * A round profile picture, or the person's initials on the given colour when
 * there is no photo (or it fails to load). Size and colours come from className.
 */
export function Avatar({
  src,
  name,
  fallback,
  className,
}: {
  src?: string | null;
  name?: string | null;
  fallback?: React.ReactNode;
  className?: string;
}) {
  const [failed, setFailed] = useState<string | null>(null);
  const show = src && failed !== src;
  return (
    <span
      className={cn(
        "relative grid shrink-0 place-items-center overflow-hidden rounded-full bg-navy font-display font-bold text-on-navy",
        className,
      )}
    >
      {show ? (
        // A plain <img>: the photo is either a small data URL (demo) or /media/avatars/* on this site.
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={name ? `${name}'s profile picture` : "Profile picture"} className="h-full w-full object-cover" onError={() => setFailed(src)} />
      ) : (
        <span aria-hidden={!!name}>{initialsOf(name) || fallback}</span>
      )}
    </span>
  );
}
