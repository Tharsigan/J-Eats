"use client";

import { enablePush, pushStatus, type PushStatus } from "@/lib/push";
import { useNotifyStore } from "@/lib/stores/notifications";
import type { Role } from "@/lib/types";
import { BellRing, Share, X } from "lucide-react";
import { useEffect, useState } from "react";

const DISMISS_KEY = "jeats-push-prompt-dismissed";

const COPY: Partial<Record<Role, string>> = {
  customer: "Know the moment your order is accepted, ready or on the way, and when your rider messages you.",
  courier: "Hear about new delivery jobs, customer messages and drop-off changes, even with the app closed.",
};

/**
 * A slim card under the header: turn on alerts for this phone. Browsers only show the
 * permission prompt after a tap, so this is a button, never an automatic prompt.
 * On an iPhone outside the Home Screen app it explains how to add J Eats first.
 */
export function PushPrompt({ role }: { role: Role }) {
  const toast = useNotifyStore((s) => s.push);
  const [status, setStatus] = useState<PushStatus | null>(null);
  const [dismissed, setDismissed] = useState(true);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let alive = true;
    void pushStatus().then((s) => {
      if (!alive) return;
      let hidden = false;
      try {
        hidden = localStorage.getItem(DISMISS_KEY) === "1";
      } catch {
        // storage unavailable: show it
      }
      setDismissed(hidden);
      setStatus(s);
    });
    return () => {
      alive = false;
    };
  }, []);

  if (!COPY[role] || dismissed || !(status === "off" || status === "ios-needs-home-screen")) return null;

  function dismiss() {
    setDismissed(true);
    try {
      localStorage.setItem(DISMISS_KEY, "1");
    } catch {
      // storage unavailable: hidden for this visit only
    }
  }

  async function turnOn() {
    setBusy(true);
    const next = await enablePush();
    setBusy(false);
    setStatus(next);
    if (next === "on") toast("Alerts are on", "You'll get order updates and messages on this device.");
    else if (next === "denied") toast("Alerts are blocked", "Allow notifications for J Eats in your browser settings to turn them on.", "error");
  }

  const ios = status === "ios-needs-home-screen";
  return (
    <div className="mx-auto max-w-7xl px-4 pt-3 lg:px-6">
      <div className="rise-in flex items-center gap-3 rounded-2xl border border-brand/25 bg-brand-soft/60 px-4 py-3 text-sm">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-brand text-on-brand">
          <BellRing aria-hidden className="h-[18px] w-[18px]" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-semibold">Get alerts on this phone</p>
          <p className="text-xs text-muted">
            {ios ? (
              <>
                On iPhone, tap <Share aria-label="Share" className="inline h-3.5 w-3.5 align-[-2px]" /> then “Add to Home Screen”, open J Eats from there and turn alerts on.
              </>
            ) : (
              COPY[role]
            )}
          </p>
        </div>
        {!ios && (
          <button
            type="button"
            onClick={() => void turnOn()}
            disabled={busy}
            className="shrink-0 rounded-full bg-brand px-4 py-2 text-xs font-bold text-on-brand hover:bg-brand-hover disabled:opacity-60"
          >
            {busy ? "Turning on…" : "Turn on"}
          </button>
        )}
        <button type="button" aria-label="Not now" onClick={dismiss} className="shrink-0 rounded-lg p-1.5 text-muted hover:bg-surface-2">
          <X className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
