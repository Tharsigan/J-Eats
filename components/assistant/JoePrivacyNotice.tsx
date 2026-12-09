import { Button } from "@/components/ui/Button";
import { ShieldCheck } from "lucide-react";
import { useState } from "react";

/** Shown before the first message (and again whenever the notice version changes). */
export function JoePrivacyNotice({ onAccept }: { onAccept: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <div className="space-y-3 text-sm">
      <div className="flex items-center gap-2 font-semibold">
        <ShieldCheck className="h-5 w-5 text-brand" /> Before you chat with Joe
      </div>
      <ul className="list-disc space-y-2 pl-5 text-muted">
        <li>
          Joe uses Google&apos;s Gemini service. Your messages, and the J-Eats data needed to answer them (such as your
          orders or wallet balance), are sent to Google to produce a reply.
        </li>
        <li>
          Don&apos;t type passwords, card numbers, phone numbers or other personal details. Joe removes those it
          recognises.
        </li>
        <li>Conversations are kept for 30 days, and you can delete one or all of them at any time.</li>
        <li>
          Joe can make mistakes. Prices, statuses and balances in the cards come from J-Eats; the app&apos;s own pages
          are the final word.
        </li>
      </ul>
      {error && <p className="text-xs text-rose-600">{error}</p>}
      <Button
        className="w-full"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          setError("");
          try {
            await onAccept();
          } catch {
            setError("Couldn't save that. Please try again.");
          } finally {
            setBusy(false);
          }
        }}
      >
        I understand
      </Button>
    </div>
  );
}
