"use client";

/**
 * Joe's chat panel state, in memory only: conversations live on the server, so
 * nothing is kept in localStorage, and signing out (or another user signing in)
 * clears it (JoeLauncher calls reset when the user changes).
 */
import { create } from "zustand";
import {
  acceptAssistantNotice,
  createAssistantConversation,
  deleteAllAssistantConversations,
  deleteAssistantConversation,
  getAssistantConversation,
  getAssistantHint,
  getAssistantStatus,
  getAssistantSuggestions,
  listAssistantConversations,
  sendAssistantMessage,
} from "../api/assistant";
import { ApiError } from "../api/client";
import type {
  AssistantCard,
  AssistantConversationSummary,
  AssistantHint,
  AssistantMessage,
  AssistantReply,
  AssistantStatus,
  JoeState as JoeFace,
} from "../types";
import { useCartStore } from "./cart";

/** Joe's face: what the mascot shows. Derived from the chat, never stored on the server. */
export type JoeMood = JoeFace;

/** The browser cart as Joe may see it: item ids and quantities, nothing else. */
export function cartContext() {
  return useCartStore
    .getState()
    .lines.slice(0, 10)
    .map((l) => ({ itemId: l.itemId, quantity: l.quantity }));
}

export type JoeFailure = { clientMessageId: string; text: string; message: string; code?: string; canRetry: boolean };

type JoeState = {
  open: boolean;
  status: AssistantStatus | null;
  conversationId: string | null;
  messages: AssistantMessage[];
  recent: AssistantConversationSummary[];
  starters: string[];
  sending: boolean;
  failure: JoeFailure | null;
  hint: AssistantHint | null;
  /** A short-lived face after something happened (an action succeeded or failed). */
  flash: { mood: JoeMood; at: number } | null;
  setOpen: (open: boolean) => void;
  reset: () => void;
  loadStatus: () => Promise<AssistantStatus | null>;
  acceptNotice: () => Promise<void>;
  loadStarters: () => Promise<void>;
  loadRecent: () => Promise<void>;
  openConversation: (id: string) => Promise<void>;
  newChat: () => void;
  send: (text: string, page?: string, clientMessageId?: string) => Promise<void>;
  deleteCurrent: () => Promise<void>;
  deleteAll: () => Promise<void>;
  setFeedback: (messageId: string, rating: "up" | "down") => void;
  loadHint: (page: string) => Promise<void>;
  /** Put the server's newer copy of a card (an action after Confirm, Cancel or an edit) in every message that shows it. */
  replaceCard: (card: AssistantCard) => void;
  setFlash: (mood: JoeMood) => void;
  /** Open the panel and ask (from the Home page). Without the privacy notice accepted it only opens. */
  openAndAsk: (text: string, page: string) => void;
};

const EMPTY = {
  open: false,
  status: null,
  conversationId: null,
  messages: [],
  recent: [],
  starters: [],
  sending: false,
  failure: null,
  hint: null,
  flash: null,
};

function newId() {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) =>
        (Number(c) ^ (Math.random() * 16) >> (Number(c) / 4)).toString(16),
      );
}

function replyToMessage(r: AssistantReply): AssistantMessage {
  return {
    id: r.messageId,
    role: "model",
    text: r.reply,
    status: r.status,
    createdAt: r.createdAt,
    language: r.language,
    cards: r.cards,
    actions: r.actions,
    suggestions: r.suggestions,
    sources: r.sources,
    redacted: r.redacted,
    feedback: null,
    mode: r.mode,
  };
}

function friendly(err: unknown): { message: string; code?: string; canRetry: boolean } {
  if (err instanceof ApiError) {
    if (err.status === 429) return { message: err.message, code: err.code, canRetry: true };
    if (err.status === 409) return { message: "Joe is answering in another window. Try again in a moment.", code: err.code, canRetry: true };
    if (err.status === 503) return { message: err.message || "Joe is not available right now.", code: err.code, canRetry: true };
    if (err.status === 0) return { message: err.message, canRetry: true };
    return { message: err.message, code: err.code, canRetry: false };
  }
  return { message: "Something went wrong. Please try again.", canRetry: true };
}

export const useJoeStore = create<JoeState>()((set, get) => ({
  ...EMPTY,
  setOpen: (open) => set({ open }),
  reset: () => set({ ...EMPTY }),

  loadStatus: async () => {
    try {
      const status = await getAssistantStatus();
      set({ status });
      return status;
    } catch {
      set({ status: null });
      return null;
    }
  },

  acceptNotice: async () => {
    const status = get().status;
    if (!status) return;
    await acceptAssistantNotice(status.noticeVersion);
    set({ status: { ...status, noticeAccepted: true } });
  },

  loadStarters: async () => {
    try {
      set({ starters: await getAssistantSuggestions() });
    } catch {
      // the panel still works without starter chips
    }
  },

  loadRecent: async () => {
    try {
      set({ recent: await listAssistantConversations() });
    } catch {
      set({ recent: [] });
    }
  },

  openConversation: async (id) => {
    const conv = await getAssistantConversation(id);
    set({ conversationId: conv.id, messages: conv.messages, failure: null });
  },

  newChat: () => set({ conversationId: null, messages: [], failure: null }),

  send: async (raw, page, retryId) => {
    const text = raw.trim();
    if (!text || get().sending) return;
    const clientMessageId = retryId ?? newId();
    const pending: AssistantMessage = {
      id: `local-${clientMessageId}`,
      role: "user",
      text,
      status: "pending",
      createdAt: new Date().toISOString(),
      clientMessageId,
    };
    set((s) => ({
      sending: true,
      failure: null,
      messages: retryId ? s.messages : [...s.messages, pending],
    }));
    try {
      let conversationId = get().conversationId;
      if (!conversationId) {
        conversationId = (await createAssistantConversation()).id;
        set({ conversationId });
      }
      const reply = await sendAssistantMessage(conversationId, text, clientMessageId, page, cartContext());
      set((s) => ({
        sending: false,
        messages: [
          ...s.messages.map((m) =>
            m.clientMessageId === clientMessageId ? { ...m, status: "ok" as const, redacted: reply.redacted } : m,
          ),
          replyToMessage(reply),
        ],
      }));
      void get().loadRecent();
    } catch (err) {
      const f = friendly(err);
      if (err instanceof ApiError && err.code === "privacy_notice_required") {
        const status = get().status;
        if (status) set({ status: { ...status, noticeAccepted: false } });
      }
      set((s) => ({
        sending: false,
        failure: { clientMessageId, text, ...f },
        messages: s.messages.map((m) => (m.clientMessageId === clientMessageId ? { ...m, status: "error" as const } : m)),
      }));
    }
  },

  deleteCurrent: async () => {
    const id = get().conversationId;
    if (id) await deleteAssistantConversation(id);
    set({ conversationId: null, messages: [], failure: null });
    await get().loadRecent();
  },

  deleteAll: async () => {
    await deleteAllAssistantConversations();
    set({ conversationId: null, messages: [], failure: null, recent: [] });
  },

  setFeedback: (messageId, rating) =>
    set((s) => ({ messages: s.messages.map((m) => (m.id === messageId ? { ...m, feedback: rating } : m)) })),

  loadHint: async (page) => {
    try {
      set({ hint: await getAssistantHint(page, cartContext()) });
    } catch {
      set({ hint: null }); // the starter chips still work
    }
  },

  replaceCard: (card) =>
    set((s) => ({
      messages: s.messages.map((m) =>
        m.cards?.some((c) => c.kind === card.kind && c.id === card.id)
          ? { ...m, cards: m.cards.map((c) => (c.kind === card.kind && c.id === card.id ? card : c)) }
          : m,
      ),
    })),

  setFlash: (mood) => set({ flash: { mood, at: Date.now() } }),

  openAndAsk: (text, page) => {
    set({ open: true });
    if (get().status?.noticeAccepted && !get().sending) void get().send(text, page);
  },
}));
