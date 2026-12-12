"use client";

import { Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import { useSyncExternalStore } from "react";
import { cn } from "@/lib/utils";

const emptySubscribe = () => () => {};

/** Labelled switch: icon and theme name, then a green track whose knob slides to dark. */
export function ThemeToggle({ className }: { className?: string }) {
  const { theme, setTheme } = useTheme();
  const ready = useSyncExternalStore(emptySubscribe, () => true, () => false);
  if (!ready) {
    return <span className={cn("inline-flex h-9 w-[5.5rem]", className)} />;
  }
  const dark = theme === "dark";
  const Icon = dark ? Moon : Sun;
  return (
    <button
      type="button"
      role="switch"
      aria-checked={dark}
      aria-label="Dark theme"
      title={dark ? "Switch to light theme" : "Switch to dark theme"}
      onClick={() => setTheme(dark ? "light" : "dark")}
      className={cn(
        "inline-flex h-9 shrink-0 items-center gap-2 rounded-full px-1.5 text-[13px] font-medium text-muted transition-colors hover:text-text",
        className,
      )}
    >
      <Icon aria-hidden className="h-4 w-4" />
      <span className="w-8 text-left">{dark ? "Dark" : "Light"}</span>
      <span aria-hidden className="relative inline-flex h-6 w-11 items-center rounded-full bg-brand transition-colors">
        <span
          className={cn(
            "absolute left-0.5 h-5 w-5 rounded-full bg-white shadow-sm transition-transform duration-200 ease-out",
            dark ? "translate-x-0" : "translate-x-5",
          )}
        />
      </span>
    </button>
  );
}
