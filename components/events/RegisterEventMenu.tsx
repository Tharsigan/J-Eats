"use client";

import type { EventType } from "@/lib/api/events";
import { ChevronDown, Clapperboard, Plus, Store } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { RegisterEventForm } from "./RegisterEventForm";

/** "+ Register Event" with a choice of Register a Stall / Register a Movie. */
export function RegisterEventMenu() {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<EventType | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);

  const choose = (t: EventType) => {
    setOpen(false);
    setForm(t);
  };

  return (
    <div className="relative" ref={box}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        className="inline-flex h-12 items-center gap-2 rounded-full bg-white px-5 text-sm font-bold text-blue-900 shadow-lg shadow-blue-950/30 transition hover:-translate-y-0.5 hover:shadow-xl"
      >
        <Plus className="h-4 w-4" /> Register Event <ChevronDown className="h-4 w-4 opacity-60" />
      </button>
      {open && (
        <div role="menu" className="absolute right-0 z-30 mt-2 w-64 overflow-hidden rounded-2xl border border-border bg-surface p-1.5 text-text shadow-2xl">
          <button role="menuitem" type="button" onClick={() => choose("stall")}
            className="flex w-full items-start gap-3 rounded-xl px-3 py-2.5 text-left hover:bg-surface-2">
            <span className="event-placeholder-stall flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-white"><Store className="h-4 w-4" /></span>
            <span><span className="block text-sm font-semibold">Register a Stall</span><span className="text-xs text-muted">Food, crafts or a fundraiser</span></span>
          </button>
          <button role="menuitem" type="button" onClick={() => choose("movie")}
            className="flex w-full items-start gap-3 rounded-xl px-3 py-2.5 text-left hover:bg-surface-2">
            <span className="event-placeholder-movie flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-white"><Clapperboard className="h-4 w-4" /></span>
            <span><span className="block text-sm font-semibold">Register a Movie</span><span className="text-xs text-muted">A screening on campus</span></span>
          </button>
        </div>
      )}
      {form && <RegisterEventForm type={form} onClose={() => setForm(null)} />}
    </div>
  );
}
