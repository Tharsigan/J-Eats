"use client";

import { cn } from "@/lib/utils";
import { X } from "lucide-react";
import { useEffect } from "react";
import { createPortal } from "react-dom";

/** A centred dialog over a dimmed (by default also blurred) backdrop. Escape or the backdrop closes it. */
export function Modal({
  title,
  onClose,
  children,
  wide = false,
  labelledBy,
  blur = true,
}: {
  title?: React.ReactNode;
  onClose: () => void;
  children: React.ReactNode;
  wide?: boolean;
  labelledBy?: string;
  /** false keeps the page behind sharp (only dimmed), e.g. the reorder dialog. */
  blur?: boolean;
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
    };
  }, [onClose]);

  return createPortal(
    <div
      className={cn(
        "fixed inset-0 z-50 flex items-end justify-center bg-[#07101f]/55 p-0 sm:items-center sm:p-4",
        blur && "backdrop-blur-[2px]",
      )}
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        className={cn(
          "relative max-h-[94vh] w-full overflow-y-auto rise-in rounded-t-2xl border border-border bg-surface text-left text-text shadow-[var(--shadow-raised)] sm:rounded-2xl",
          wide ? "sm:max-w-4xl" : "sm:max-w-2xl",
        )}
        onClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="absolute right-4 top-4 z-10 rounded-lg bg-surface-2 p-2 text-muted transition-colors hover:text-text"
        >
          <X className="h-4 w-4" />
        </button>
        {title && <div className="px-5 pt-5 sm:px-7 sm:pt-6">{title}</div>}
        {children}
      </div>
    </div>,
    document.body,
  );
}

/** A full-screen view of an image, kept at its own proportions. */
export function ImageLightbox({ src, alt, onClose }: { src: string; alt: string; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return createPortal(
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-[#07101f]/85 p-4" onClick={onClose}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt={alt} className="max-h-[90vh] max-w-full rounded-2xl object-contain shadow-2xl" />
      <button type="button" onClick={onClose} aria-label="Close preview"
        className="absolute right-5 top-5 rounded-full bg-white/15 p-2 text-white hover:bg-white/25">
        <X className="h-5 w-5" />
      </button>
    </div>,
    document.body,
  );
}
