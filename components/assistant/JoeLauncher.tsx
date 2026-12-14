"use client";

import { JoeMascot } from "./JoeMascot";
import { JoePanel } from "./JoePanel";
import { joeAvailable } from "@/lib/api/assistant";
import { useJoeStore } from "@/lib/stores/assistant";
import { useAuthStore } from "@/lib/stores/auth";
import { X } from "lucide-react";
import { useEffect, useRef } from "react";

/**
 * The "Ask Joe" button, bottom-right in every signed-in workspace. Hidden when
 * the app runs on the browser mock (Joe needs the live API) or the server says
 * Joe is off (no key, switched off by an admin, or the SDK missing).
 */
export function JoeLauncher() {
  const userId = useAuthStore((s) => s.user?.id ?? null);
  const open = useJoeStore((s) => s.open);
  const status = useJoeStore((s) => s.status);
  const setOpen = useJoeStore((s) => s.setOpen);
  const reset = useJoeStore((s) => s.reset);
  const loadStatus = useJoeStore((s) => s.loadStatus);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const owner = useRef<string | null>(null);
  const available = joeAvailable();

  // A different user (or none) on this browser: forget the last user's chat panel.
  useEffect(() => {
    if (owner.current !== userId) {
      owner.current = userId;
      reset();
      if (userId && available) void loadStatus();
    }
  }, [userId, available, reset, loadStatus]);

  if (!available || !userId || !status?.enabled) return null;

  const close = () => {
    setOpen(false);
    buttonRef.current?.focus();
  };

  return (
    <>
      {open && <JoePanel onClose={close} />}
      <button
        ref={buttonRef}
        type="button"
        aria-label={open ? "Close Joe" : "Ask Joe"}
        aria-expanded={open}
        onClick={() => {
          if (open) close();
          else {
            setOpen(true);
            void loadStatus();
          }
        }}
        className="fixed bottom-[calc(5.25rem+var(--dock-h,0rem)+env(safe-area-inset-bottom))] right-4 z-50 hidden h-14 w-14 items-center justify-center rounded-full border-2 border-brand bg-navy text-white shadow-[var(--shadow-raised)] transition hover:scale-105 motion-reduce:hover:scale-100 md:bottom-[calc(1.5rem+var(--dock-h,0rem))] md:right-6 sm:flex [&:not([aria-expanded=true])]:flex"
      >
        {open ? <X className="h-6 w-6" /> : <JoeMascot state="idle" size={52} decorative className="-mt-1" />}
      </button>
    </>
  );
}
