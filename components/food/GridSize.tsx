"use client";

import { cn } from "@/lib/utils";
import { LayoutGrid } from "lucide-react";
import { useSyncExternalStore } from "react";

/** Meals per row on wide screens (fewer on narrow ones). 4 by default; the choice is remembered. */
export const COLUMN_CHOICES = [3, 4, 5] as const;
export type Cols = (typeof COLUMN_CHOICES)[number];
const DEFAULT_COLS: Cols = 4;
const KEY = "jeats-explore-cols";

/** Grid classes per choice: always two per row on phones, the chosen number from laptop width up. */
export const GRID: Record<Cols, string> = {
  3: "grid-cols-2 lg:grid-cols-3",
  4: "grid-cols-2 md:grid-cols-3 lg:grid-cols-4",
  5: "grid-cols-2 sm:grid-cols-3 md:grid-cols-4 xl:grid-cols-5",
};

function read(): Cols {
  const saved = Number(window.localStorage.getItem(KEY));
  return (COLUMN_CHOICES as readonly number[]).includes(saved) ? (saved as Cols) : DEFAULT_COLS;
}

function subscribe(onChange: () => void) {
  window.addEventListener(KEY, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(KEY, onChange);
    window.removeEventListener("storage", onChange);
  };
}

/** The remembered grid size (localStorage), shared by Explore Food and the canteen pages. */
export function useGridCols() {
  const cols = useSyncExternalStore(subscribe, read, () => DEFAULT_COLS);
  const setCols = (n: Cols) => {
    window.localStorage.setItem(KEY, String(n));
    window.dispatchEvent(new Event(KEY));
  };
  return [cols, setCols] as const;
}

export function GridSizeToggle({ cols, onChange }: { cols: Cols; onChange: (n: Cols) => void }) {
  return (
    <div role="radiogroup" aria-label="Meals per row" className="hidden items-center rounded-full border border-border bg-surface p-0.5 sm:flex">
      <LayoutGrid aria-hidden className="mx-1.5 h-3.5 w-3.5 text-muted" />
      {COLUMN_CHOICES.map((n) => (
        <button
          key={n}
          type="button"
          role="radio"
          aria-checked={cols === n}
          aria-label={`${n} per row`}
          title={`${n} per row`}
          onClick={() => onChange(n)}
          className={cn(
            "num h-7 w-7 rounded-full text-xs font-semibold transition-colors",
            cols === n ? "bg-navy text-on-navy dark:bg-blue-soft dark:text-blue" : "text-muted hover:text-text",
          )}
        >
          {n}
        </button>
      ))}
    </div>
  );
}
