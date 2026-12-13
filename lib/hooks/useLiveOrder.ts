"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { API_BASE, currentSession } from "../api/client";
import {
  getMessages,
  liveMapAvailable,
  liveTicket,
  simulatedGps,
  type ChatMessage,
  type Conversation,
  type TrackingView,
} from "../api/tracking";

type Loader = () => Promise<TrackingView | undefined>;

export type LiveOrder = {
  view: TrackingView | undefined;
  messages: ChatMessage[];
  conversation: Omit<Conversation, "messages"> | undefined;
  otherLastReadId: number;
  /** "live" while the stream is open, "polling" while it reconnects (REST every 10 s keeps the page fresh). */
  connection: "live" | "polling" | "off";
  reload: () => Promise<void>;
  addMessage: (m: ChatMessage) => void;
};

function mergeMessages(old: ChatMessage[], fresh: ChatMessage[]) {
  const byId = new Map(old.map((m) => [m.id, m]));
  for (const m of fresh) byId.set(m.id, m);
  return [...byId.values()].sort((a, b) => a.id - b.id);
}

/**
 * Follow one order live: its tracking view (already filtered for my role by the
 * server) and its chat. One EventSource per page via GET /api/live with a
 * single-use ticket; on a drop it falls back to REST every 10 s and reconnects
 * with backoff. Never invents positions: with the real API, no server means no marker.
 * In the full browser demo it polls the simulated GPS instead (labelled on screen).
 */
export function useLiveOrder(orderId: string | undefined, load: Loader, withChat = true): LiveOrder {
  const [view, setView] = useState<TrackingView>();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [conversation, setConversation] = useState<Omit<Conversation, "messages">>();
  const [otherLastReadId, setOtherLastReadId] = useState(0);
  const [connection, setConnection] = useState<LiveOrder["connection"]>("off");
  const lastId = useRef(0);
  const loadRef = useRef(load);
  useEffect(() => {
    loadRef.current = load;
  });

  const reload = useCallback(async () => {
    if (!orderId || !liveMapAvailable()) return;
    try {
      const v = await loadRef.current();
      if (v) setView(v);
    } catch {
      // keep the last view; the banner shows the connection state
    }
    // The browser demo has no chat server; only its simulated GPS.
    if (withChat && !simulatedGps()) {
      try {
        const c = await getMessages(orderId, lastId.current);
        if (c) {
          const { messages: fresh, ...rest } = c;
          setConversation(rest);
          setOtherLastReadId(rest.otherLastReadId);
          if (fresh.length) {
            lastId.current = Math.max(lastId.current, fresh[fresh.length - 1].id);
            setMessages((old) => mergeMessages(old, fresh));
          }
        }
      } catch {
        // chat not open yet (no rider) or not mine
      }
    }
  }, [orderId, withChat]);

  const addMessage = useCallback((m: ChatMessage) => {
    lastId.current = Math.max(lastId.current, m.id);
    setMessages((old) => mergeMessages(old, [m]));
  }, []);

  useEffect(() => {
    if (!orderId || !liveMapAvailable() || typeof window === "undefined") return;
    if (simulatedGps()) {
      // Browser demo: the simulated rider moves every few seconds; no stream to open.
      void reload();
      const tick = window.setInterval(() => void reload(), 3_000);
      return () => window.clearInterval(tick);
    }
    let source: EventSource | null = null;
    let stopped = false;
    let failures = 0;
    let retryTimer: number | undefined;
    // Initial state through REST (fast), then the stream keeps it fresh.
    void reload();
    const poll = window.setInterval(() => {
      if (!source || source.readyState !== EventSource.OPEN) void reload();
    }, 10_000);

    const retry = () => {
      source?.close();
      source = null;
      setConnection("polling");
      if (stopped) return;
      failures += 1;
      retryTimer = window.setTimeout(connect, Math.min(30_000, 1_500 * 2 ** Math.min(failures, 5)));
    };

    async function connect() {
      if (stopped || !currentSession() || typeof EventSource === "undefined") return;
      try {
        const t = await liveTicket([orderId!]);
        if (stopped) return;
        source = new EventSource(
          `${API_BASE}/live?ticket=${encodeURIComponent(t.ticket)}&since=${lastId.current}`,
        );
        const parse = <T,>(e: Event) => {
          try {
            return JSON.parse((e as MessageEvent).data) as T;
          } catch {
            return undefined;
          }
        };
        source.addEventListener("hello", () => {
          failures = 0;
          setConnection("live");
        });
        source.addEventListener("tracking.snapshot", (e) => {
          const v = parse<TrackingView>(e);
          if (v && v.orderId === orderId) setView((old) => (old && old.seq > v.seq && old.serverTime > v.serverTime ? old : v));
        });
        source.addEventListener("tracking.ended", () => void reload());
        source.addEventListener("chat.message", (e) => {
          const d = parse<{ orderId: string; messages: ChatMessage[] }>(e);
          if (d?.messages?.length) {
            lastId.current = Math.max(lastId.current, d.messages[d.messages.length - 1].id);
            setMessages((old) => mergeMessages(old, d.messages));
          }
        });
        source.addEventListener("chat.read", (e) => {
          const d = parse<{ otherLastReadId: number }>(e);
          if (d) setOtherLastReadId(d.otherLastReadId);
        });
        source.addEventListener("bye", (e) => {
          const reason = parse<{ reason?: string }>(e)?.reason;
          source?.close();
          source = null;
          if (stopped) return;
          if (reason === "reconnect") retryTimer = window.setTimeout(connect, 300);
          else setConnection("off");
        });
        source.onerror = retry;
      } catch {
        retry();
      }
    }

    void connect();
    return () => {
      stopped = true;
      window.clearInterval(poll);
      if (retryTimer) window.clearTimeout(retryTimer);
      source?.close();
    };
  }, [orderId, reload]);

  return { view, messages, conversation, otherLastReadId, connection, reload, addMessage };
}
