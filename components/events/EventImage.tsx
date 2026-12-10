"use client";

import { privateImageUrl, publicImageSrc, type CampusEvent } from "@/lib/api/events";
import { cn } from "@/lib/utils";
import { Clapperboard, Store } from "lucide-react";
import { useEffect, useState } from "react";

/**
 * An event's image in a fixed 3:4 frame. The image is cropped to fill the frame (object-fit: cover),
 * never stretched. Approved events load it directly; pending or rejected ones (only their student and
 * admins can see them) load it with the sign-in token.
 */
export function EventImage({
  event,
  restricted = false,
  className,
  rounded = "rounded-2xl",
  onOpen,
}: {
  event: CampusEvent;
  restricted?: boolean;
  className?: string;
  rounded?: string;
  onOpen?: (src: string) => void;
}) {
  const direct = restricted ? undefined : publicImageSrc(event);
  const [loaded, setLoaded] = useState<{ id: string; src?: string } | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!restricted || !event.hasImage) return;
    let url: string | undefined;
    let live = true;
    privateImageUrl(event)
      .then((u) => {
        url = u;
        if (live) setLoaded({ id: event.id, src: u });
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
      if (url?.startsWith("blob:")) URL.revokeObjectURL(url);
    };
  }, [restricted, event]);

  const src = direct ?? (loaded?.id === event.id ? loaded.src : undefined);
  const Icon = event.type === "movie" ? Clapperboard : Store;

  return (
    <div className={cn("event-media relative", rounded, className)}>
      {src && !failed ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={src}
          alt={`${event.type === "movie" ? "Poster" : "Image"} for ${event.title}`}
          loading="lazy"
          onError={() => setFailed(true)}
          onClick={onOpen ? () => onOpen(src) : undefined}
          className={onOpen ? "cursor-zoom-in" : undefined}
        />
      ) : (
        <div
          className={cn(
            "flex h-full w-full flex-col items-center justify-center gap-2 p-4 text-center text-white/90",
            event.type === "movie" ? "event-placeholder-movie" : "event-placeholder-stall",
          )}
        >
          <Icon className="h-9 w-9 opacity-80" />
          <span className="line-clamp-3 text-sm font-semibold">{event.title}</span>
          {event.hasImage && !failed && restricted && <span className="text-xs opacity-70">Loading image…</span>}
        </div>
      )}
    </div>
  );
}
