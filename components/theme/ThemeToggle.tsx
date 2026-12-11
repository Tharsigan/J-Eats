"use client";

import { Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import { useSyncExternalStore } from "react";
import { cn } from "@/lib/utils";

const emptySubscribe = () => () => {};

/** Two-state switch: the active theme's icon sits on a raised thumb. */
export function ThemeToggle({ className }: { className?: string }) {
  const { theme, setTheme } = useTheme();
  const ready = useSyncExternalStore(emptySubscribe, () => true, () => false);
  if (!ready) {
    return <span className={cn("inline-flex h-9 w-[4.25rem] rounded-lg border border-border", className)} />;
  }
  const dark = theme === "dark";
  return (
    <button
      type="button"
      role="switch"
      aria-checked={dark}
      aria-label={dark ? "Dark theme on. Switch to light theme" : "Light theme on. Switch to dark theme"}
      title={dark ? "Switch to light theme" : "Switch to dark theme"}
      onClick={() => setTheme(dark ? "light" : "dark")}
      className={cn(
        "relative inline-flex h-9 w-[4.25rem] shrink-0 items-center rounded-lg border border-border bg-surface-2 p-0.5 transition-colors hover:border-border-strong",
        className,
      )}
    >
      <span
        aria-hidden
        className={cn(
          "absolute top-0.5 h-[calc(100%-4px)] w-[calc(50%-2px)] rounded-md bg-surface shadow-[var(--shadow)] transition-transform duration-200 ease-out",
          dark ? "translate-x-[calc(100%)]" : "translate-x-0",
        )}
      />
      <span className="relative z-10 grid w-1/2 place-items-center">
        <Sun className={cn("h-4 w-4 transition-colors", dark ? "text-subtle" : "text-warn")} />
      </span>
      <span className="relative z-10 grid w-1/2 place-items-center">
        <Moon className={cn("h-4 w-4 transition-colors", dark ? "text-blue" : "text-subtle")} />
      </span>
    </button>
  );
}
