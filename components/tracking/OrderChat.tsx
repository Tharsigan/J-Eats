"use client";

import { Button } from "@/components/ui/Button";
import { ApiError } from "@/lib/api/client";
import { markMessagesRead, reportMessage, sendMessage, type ChatMessage, type Conversation } from "@/lib/api/tracking";
import { useEffect, useRef, useState } from "react";

type Pending = { clientId: string; body: string; failed?: boolean };

function newClientId() {
  return (globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`).replace(/[^A-Za-z0-9_-]/g, "").slice(0, 36);
}

/**
 * Customer <-> rider chat for one order. Plain text only; the server refuses handover
 * codes, card numbers and passwords, so the page reminds people not to send them.
 * Sends are idempotent (clientId): a retry after a dropped connection never doubles a message.
 */
export function OrderChat({
  orderId,
  messages,
  conversation,
  otherLastReadId,
  onSent,
  otherName,
}: {
  orderId: string;
  messages: ChatMessage[];
  conversation: Omit<Conversation, "messages"> | undefined;
  otherLastReadId: number;
  onSent: (m: ChatMessage) => void;
  otherName: string;
}) {
  const [text, setText] = useState("");
  const [pending, setPending] = useState<Pending[]>([]);
  const [error, setError] = useState("");
  const list = useRef<HTMLDivElement>(null);
  const lastRead = useRef(0);

  const newest = messages.length ? messages[messages.length - 1].id : 0;
  useEffect(() => {
    list.current?.scrollTo({ top: list.current.scrollHeight });
    const incoming = [...messages].reverse().find((m) => !m.mine)?.id ?? 0;
    if (incoming > lastRead.current && document.visibilityState === "visible") {
      lastRead.current = incoming;
      void markMessagesRead(orderId, incoming).catch(() => {});
    }
  }, [newest, messages, orderId, pending.length]);

  async function send(body: string, kind: "text" | "quick" = "text", clientId = newClientId()) {
    const trimmed = body.trim();
    if (!trimmed) return;
    setError("");
    setPending((p) => [...p.filter((x) => x.clientId !== clientId), { clientId, body: trimmed }]);
    if (kind === "text") setText("");
    try {
      const m = await sendMessage(orderId, trimmed, clientId, kind);
      setPending((p) => p.filter((x) => x.clientId !== clientId));
      onSent(m);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 422 || err.status === 400 || err.status === 409)) {
        setPending((p) => p.filter((x) => x.clientId !== clientId));
        setError(err.message);
        if (kind === "text") setText(trimmed);
      } else {
        setPending((p) => p.map((x) => (x.clientId === clientId ? { ...x, failed: true } : x)));
      }
    }
  }

  const open = conversation?.open ?? false;
  const shown = messages.filter((m) => !pending.some((p) => p.clientId === m.clientId));

  return (
    <div className="flex flex-col gap-2">
      <div ref={list} className="max-h-72 min-h-24 space-y-2 overflow-y-auto rounded-xl bg-surface-2 p-3 text-sm" aria-live="polite">
        {!shown.length && !pending.length && (
          <p className="text-muted">{open ? `Say hello to ${otherName}. Never send your handover code here.` : "The chat opens when a rider accepts your delivery."}</p>
        )}
        {shown.map((m) =>
          m.senderRole === "system" ? (
            <p key={m.id} className="text-center text-xs text-muted">{m.body}</p>
          ) : (
            <div key={m.id} className={`flex ${m.mine ? "justify-end" : "justify-start"}`}>
              <div className={`group max-w-[80%] rounded-2xl px-3 py-2 ${m.mine ? "bg-brand text-white" : "bg-surface"}`}>
                <p className="whitespace-pre-wrap break-words">{m.body ?? <em className="opacity-70">Message removed after 30 days</em>}</p>
                <p className={`mt-0.5 text-[10px] ${m.mine ? "text-white/80" : "text-muted"}`}>
                  {new Date(m.createdAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                  {m.mine && (m.id <= otherLastReadId ? " · Seen" : " · Sent")}
                  {!m.mine && m.body && (
                    <button
                      type="button"
                      className="ml-2 underline opacity-0 group-hover:opacity-100 focus:opacity-100"
                      onClick={() => void reportMessage(orderId, m.id).then(() => setError("Reported to J Eats. Thank you."))}
                    >
                      Report
                    </button>
                  )}
                </p>
              </div>
            </div>
          ),
        )}
        {pending.map((p) => (
          <div key={p.clientId} className="flex justify-end">
            <div className="max-w-[80%] rounded-2xl bg-brand/60 px-3 py-2 text-white">
              <p className="whitespace-pre-wrap break-words">{p.body}</p>
              <p className="mt-0.5 text-[10px] text-white/80">
                {p.failed ? (
                  <button type="button" className="underline" onClick={() => void send(p.body, "text", p.clientId)}>
                    Not sent · tap to retry
                  </button>
                ) : (
                  "Sending…"
                )}
              </p>
            </div>
          </div>
        ))}
      </div>
      {open && (
        <>
          <div className="flex flex-wrap gap-1.5">
            {(conversation?.quickReplies ?? []).map((q) => (
              <button key={q} type="button" className="rounded-full border border-border px-2.5 py-1 text-xs hover:bg-surface-2" onClick={() => void send(q, "quick")}>
                {q}
              </button>
            ))}
          </div>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              void send(text);
            }}
          >
            <input
              className="field flex-1"
              maxLength={500}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={`Message ${otherName}`}
              aria-label={`Message ${otherName}`}
            />
            <Button type="submit" size="sm" disabled={!text.trim()}>
              Send
            </Button>
          </form>
        </>
      )}
      {error && <p className="text-xs text-muted">{error}</p>}
    </div>
  );
}
