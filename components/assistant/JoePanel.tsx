"use client";

import { JoeMascot } from "./JoeMascot";
import { JoeVoiceInput } from "./JoeVoiceInput";
import { JoeActions, JoeCard } from "./JoeCards";
import { JoePrivacyNotice } from "./JoePrivacyNotice";
import { JoeText } from "./JoeText";
import { Button } from "@/components/ui/Button";
import { sendAssistantFeedback } from "@/lib/api/assistant";
import { useJoeStore, type JoeMood } from "@/lib/stores/assistant";
import type { AssistantMessage } from "@/lib/types";
import { cn } from "@/lib/utils";
import { mergeTranscript } from "@/lib/voice";
import { History, MessageSquarePlus, Send, ThumbsDown, ThumbsUp, Trash2, X } from "lucide-react";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

function time(iso: string) {
  try {
    return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  } catch {
    return "";
  }
}

function Feedback({ message }: { message: AssistantMessage }) {
  const setFeedback = useJoeStore((s) => s.setFeedback);
  if (message.id.startsWith("local-") || message.status !== "ok") return null;
  const rate = (rating: "up" | "down") => {
    setFeedback(message.id, rating);
    void sendAssistantFeedback(message.id, rating).catch(() => {});
  };
  return (
    <div className="flex items-center gap-1 text-muted">
      <button
        type="button"
        aria-label="Helpful"
        aria-pressed={message.feedback === "up"}
        onClick={() => rate("up")}
        className={cn("rounded-full p-1 hover:text-brand", message.feedback === "up" && "text-brand")}
      >
        <ThumbsUp className="h-3.5 w-3.5" />
      </button>
      <button
        type="button"
        aria-label="Not helpful"
        aria-pressed={message.feedback === "down"}
        onClick={() => rate("down")}
        className={cn("rounded-full p-1 hover:text-danger", message.feedback === "down" && "text-danger")}
      >
        <ThumbsDown className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

function Bubble({ message, last, onAsk, onNavigate }: {
  message: AssistantMessage;
  last: boolean;
  onAsk: (text: string) => void;
  onNavigate: () => void;
}) {
  if (message.role === "user") {
    return (
      <div className="flex flex-col items-end gap-1">
        <div
          title={time(message.createdAt)}
          className={cn(
            "max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-brand px-3.5 py-2 text-sm text-on-brand",
            message.status === "error" && "opacity-60",
          )}
        >
          {message.text}
        </div>
        {message.redacted && (
          <span className="text-[11px] text-muted">Personal details were removed from your message.</span>
        )}
      </div>
    );
  }
  return (
    <div className="flex flex-col items-start gap-2">
      <div title={time(message.createdAt)} className="max-w-[92%] rounded-2xl rounded-bl-md bg-surface-2 px-3.5 py-2.5 text-sm">
        <JoeText text={message.text} />
      </div>
      {message.mode?.startsWith("fallback") && (
        <span className="text-[11px] text-muted">Basic mode: Joe&apos;s AI is busy, so this answer came from J-Eats data directly.</span>
      )}
      {!!message.cards?.length && (
        <div className="flex w-full flex-col gap-2">
          {message.cards.map((c) => (
            <JoeCard key={`${c.kind}-${c.id}`} card={c} onNavigate={onNavigate} />
          ))}
        </div>
      )}
      {!!message.actions?.length && <JoeActions actions={message.actions} onNavigate={onNavigate} />}
      {!!message.sources?.length && (
        <p className="text-[11px] text-muted">From J-Eats help: {message.sources.map((s) => s.section).join(" · ")}</p>
      )}
      <Feedback message={message} />
      {last && !!message.suggestions?.length && (
        <div className="flex flex-wrap gap-2">
          {message.suggestions.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => onAsk(s)}
              className="rounded-full border border-border bg-surface px-3 py-1.5 text-xs hover:border-brand/40 hover:text-brand"
            >
              {s}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Typing() {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setSlow(true), 8000);
    return () => clearTimeout(t);
  }, []);
  return (
    <div className="flex items-center gap-2" role="status" aria-live="polite">
      <JoeMascot state="thinking" size={30} decorative />
      <span className="flex gap-1 rounded-2xl rounded-bl-md bg-surface-2 px-3.5 py-3">
        {[0, 150, 300].map((d) => (
          <span key={d} className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted" style={{ animationDelay: `${d}ms` }} />
        ))}
      </span>
      <span className="text-xs text-muted">{slow ? "Still checking…" : "Joe is thinking"}</span>
    </div>
  );
}

/** What Joe's face shows: thinking while waiting, talking right after an answer, a short flash after an action. */
function useMood(): JoeMood {
  const sending = useJoeStore((s) => s.sending);
  const failure = useJoeStore((s) => s.failure);
  const flash = useJoeStore((s) => s.flash);
  const last = useJoeStore((s) => s.messages[s.messages.length - 1]);
  const empty = useJoeStore((s) => s.messages.length === 0);
  const [now, setNow] = useState(() => Date.now());
  const [openedAt] = useState(() => Date.now());
  const answeredAt = last?.role === "model" && !last.id.startsWith("local-") ? Date.parse(last.createdAt) : 0;
  // Re-render once the short-lived faces end.
  useEffect(() => {
    const t = setTimeout(() => setNow(Date.now()), 3200);
    return () => clearTimeout(t);
  }, [flash, answeredAt, sending]);
  if (sending) return "thinking";
  if (flash && now - flash.at < 3000) return flash.mood;
  if (failure) return "error";
  if (answeredAt && now - answeredAt < 3000) {
    if (last?.status === "blocked" || last?.status === "error") return "confused";
    if (last?.cards?.some((c) => c.kind === "item")) return "recommending";
    return "talking";
  }
  if (empty && now - openedAt < 3000) return "welcome";
  return "idle";
}

export function JoePanel({ onClose }: { onClose: () => void }) {
  const pathname = usePathname();
  const s = useJoeStore();
  const [text, setText] = useState("");
  const [menu, setMenu] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const max = s.status?.maxMessageChars ?? 1000;
  const accepted = !!s.status?.noticeAccepted;
  const { loadStarters, loadRecent, loadHint } = s;
  const mood = useMood();

  useEffect(() => {
    if (!accepted) return;
    void loadStarters();
    void loadRecent();
  }, [accepted, loadStarters, loadRecent]);

  // The greeting and chips follow the page that is open (no AI call).
  useEffect(() => {
    if (accepted && pathname) void loadHint(pathname);
  }, [accepted, pathname, loadHint]);

  useEffect(() => {
    inputRef.current?.focus();
  }, [accepted]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [s.messages.length, s.sending, s.failure]);

  const voice = s.status?.voice;
  // Spoken words go after what is typed, never over it, and are never sent by themselves.
  const addSpoken = useCallback(
    (spoken: string) => {
      setText((prev) => mergeTranscript(prev, spoken, max));
      requestAnimationFrame(() => {
        const el = inputRef.current;
        if (!el) return;
        el.focus();
        el.setSelectionRange(el.value.length, el.value.length);
        el.style.height = "auto";
        el.style.height = `${Math.min(el.scrollHeight, 128)}px`;
      });
    },
    [max],
  );

  const ask = (value: string) => {
    if (!value.trim() || s.sending || value.length > max) return;
    setText("");
    void s.send(value, pathname);
  };

  const confirmDelete = async (all: boolean) => {
    setMenu(false);
    const msg = all ? "Delete all your chats with Joe? This can't be undone." : "Delete this chat? This can't be undone.";
    if (!window.confirm(msg)) return;
    await (all ? s.deleteAll() : s.deleteCurrent());
  };

  return (
    <section
      role="dialog"
      aria-label="Joe, the J-Eats assistant"
      className="fixed inset-0 z-50 flex flex-col bg-surface sm:inset-auto sm:bottom-24 sm:right-6 sm:h-[600px] sm:max-h-[calc(100vh-8rem)] sm:w-[400px] sm:overflow-hidden sm:rounded-2xl sm:border sm:border-border sm:shadow-[var(--shadow-raised)]"
      onKeyDown={(e) => {
        if (e.key === "Escape") onClose();
      }}
    >
      <header className="flex items-center gap-2 bg-navy px-4 py-3 text-on-navy">
        <span className="relative flex h-11 w-11 items-center justify-center">
          <JoeMascot state={mood} size={44} />
          <span aria-hidden className="absolute -bottom-0.5 -right-0.5 h-3 w-3 rounded-full border-2 border-navy bg-[#8fe3a8]" />
        </span>
        <span className="min-w-0 flex-1 leading-tight">
          <span className="block font-display text-sm font-bold text-white">Joe</span>
          <span className="block text-xs text-white/65" aria-live="polite">
            {mood === "thinking" ? "Checking J-Eats…" : "J-Eats assistant · you confirm every action"}
          </span>
        </span>
        {accepted && (
          <>
            <button type="button" aria-label="New chat" title="New chat" onClick={s.newChat} className="rounded-full p-2 text-white/80 hover:bg-white/10 hover:text-white">
              <MessageSquarePlus className="h-4 w-4" />
            </button>
            <div className="relative">
              <button
                type="button"
                aria-label="Recent chats"
                aria-expanded={menu}
                title="Recent chats"
                onClick={() => setMenu((v) => !v)}
                className="rounded-full p-2 text-white/80 hover:bg-white/10 hover:text-white"
              >
                <History className="h-4 w-4" />
              </button>
              {menu && (
                <div className="absolute right-0 top-10 z-10 w-64 rounded-2xl border border-border bg-surface p-2 text-sm text-text shadow-[var(--shadow-raised)]">
                  <p className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wide text-muted">Recent chats</p>
                  {s.recent.length === 0 && <p className="px-2 py-1 text-xs text-muted">No chats yet.</p>}
                  <div className="max-h-56 overflow-y-auto">
                    {s.recent.map((c) => (
                      <button
                        key={c.id}
                        type="button"
                        onClick={() => {
                          setMenu(false);
                          void s.openConversation(c.id);
                        }}
                        className={cn(
                          "block w-full truncate rounded-xl px-2 py-1.5 text-left hover:bg-surface-2",
                          c.id === s.conversationId && "text-brand",
                        )}
                      >
                        {c.title}
                      </button>
                    ))}
                  </div>
                  <div className="mt-1 border-t border-border pt-1">
                    {s.conversationId && (
                      <button type="button" onClick={() => void confirmDelete(false)} className="flex w-full items-center gap-2 rounded-xl px-2 py-1.5 text-left text-danger hover:bg-surface-2">
                        <Trash2 className="h-3.5 w-3.5" /> Delete this chat
                      </button>
                    )}
                    <button type="button" onClick={() => void confirmDelete(true)} className="flex w-full items-center gap-2 rounded-xl px-2 py-1.5 text-left text-danger hover:bg-surface-2">
                      <Trash2 className="h-3.5 w-3.5" /> Delete all my chats
                    </button>
                  </div>
                </div>
              )}
            </div>
          </>
        )}
        <button type="button" aria-label="Close" onClick={onClose} className="rounded-full p-2 text-white/80 hover:bg-white/10 hover:text-white">
          <X className="h-4 w-4" />
        </button>
      </header>

      <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4">
        {!accepted ? (
          <JoePrivacyNotice onAccept={s.acceptNotice} />
        ) : (
          <>
            {s.messages.length === 0 && (
              <div className="space-y-3">
                <div className="flex flex-col items-center gap-2 pt-2 text-center motion-safe:animate-[rise-in_.4s_ease-out]">
                  <JoeMascot state={mood} variant="full" size={150} priority />
                  <p className="font-display text-base font-bold">Hi, I&apos;m Joe</p>
                  <p className="-mt-2 text-xs text-muted">Your AI food assistant</p>
                </div>
                <p className="rounded-2xl rounded-bl-md bg-surface-2 px-3.5 py-3 text-sm">
                  {s.hint?.greeting ??
                    "Ask me about food on campus, your orders, payments or how J-Eats works."}{" "}
                  When I get something ready for you, nothing happens until you press Confirm. I answer in English and Tamil, and Sinhala in beta.
                </p>
                <div className="flex flex-wrap gap-2">
                  {Array.from(new Set([...(s.hint?.suggestions ?? []), ...s.starters])).slice(0, 6).map((q) => (
                    <button
                      key={q}
                      type="button"
                      onClick={() => ask(q)}
                      className="rounded-full border border-border bg-surface px-3 py-1.5 text-xs font-medium transition-colors hover:border-brand/40 hover:bg-brand-soft hover:text-brand"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {s.messages.map((m, i) => (
              <Bubble
                key={m.id}
                message={m}
                last={i === s.messages.length - 1 && !s.sending}
                onAsk={ask}
                onNavigate={onClose}
              />
            ))}
            {s.sending && <Typing />}
            {s.failure && (
              <div className="note-danger rounded-xl px-3 py-2 text-xs">
                <p>{s.failure.message}</p>
                {s.failure.canRetry && (
                  <button
                    type="button"
                    className="mt-1 font-semibold underline"
                    onClick={() => void s.send(s.failure!.text, pathname, s.failure!.clientMessageId)}
                  >
                    Retry
                  </button>
                )}
              </div>
            )}
            <div ref={endRef} />
          </>
        )}
      </div>

      {accepted && (
        <form
          className="relative border-t border-border px-3 py-3"
          onSubmit={(e) => {
            e.preventDefault();
            ask(text);
          }}
        >
          <div className="flex items-end gap-2">
            <textarea
              ref={inputRef}
              value={text}
              rows={1}
              maxLength={max}
              placeholder="Ask Joe…"
              aria-label="Message Joe"
              onChange={(e) => {
                setText(e.target.value);
                e.target.style.height = "auto";
                e.target.style.height = `${Math.min(e.target.scrollHeight, 128)}px`;
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  ask(text);
                }
              }}
              className="max-h-32 min-h-10 flex-1 resize-none rounded-2xl border border-border-strong bg-bg-elevated px-3.5 py-2.5 text-sm outline-none transition-[border-color,box-shadow] focus:border-brand focus:shadow-[0_0_0_3px_color-mix(in_srgb,var(--brand)_18%,transparent)]"
            />
            {voice?.enabled && <JoeVoiceInput maxSeconds={voice.maxSeconds} onTranscript={addSpoken} />}
            <Button type="submit" size="sm" aria-label="Send" disabled={s.sending || !text.trim()} className="!h-10 !w-10 shrink-0 !px-0">
              <Send className="h-4 w-4" />
            </Button>
          </div>
          {text.length > max - 100 && (
            <p className="mt-1 text-right text-[11px] text-muted">
              {text.length} / {max}
            </p>
          )}
        </form>
      )}
    </section>
  );
}
