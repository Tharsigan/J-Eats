/**
 * Joe, the J-Eats AI assistant. Joe always needs the live Flask API: the Gemini
 * key lives only on the server, so there is no browser mock. Without the API
 * (or with NEXT_PUBLIC_LIVE_FEATURES lacking "assistant" while mocks are on)
 * `joeAvailable()` is false and the launcher stays hidden.
 *
 * Chat writes use apiFetch's quiet mode: they don't refresh the rest of the app.
 */
import type {
  AssistantActionCard,
  AssistantConversation,
  AssistantHint,
  AssistantConversationSummary,
  AssistantReply,
  AssistantStatus,
  AssistantTranscript,
  AssistantUsage,
} from "../types";
import { apiFetch, currentSession, isLive } from "./client";

export function joeAvailable() {
  return isLive("assistant");
}

export async function getAssistantStatus(): Promise<AssistantStatus> {
  return apiFetch("/ai/status");
}

export async function acceptAssistantNotice(noticeVersion: number): Promise<void> {
  await apiFetch("/ai/privacy/accept", { method: "POST", body: JSON.stringify({ noticeVersion }) }, { quiet: true });
}

export async function listAssistantConversations(): Promise<AssistantConversationSummary[]> {
  if (!currentSession()) return [];
  return apiFetch("/ai/conversations");
}

export async function createAssistantConversation(): Promise<{ id: string }> {
  return apiFetch("/ai/conversations", { method: "POST" }, { quiet: true });
}

export async function getAssistantConversation(id: string): Promise<AssistantConversation> {
  return apiFetch(`/ai/conversations/${encodeURIComponent(id)}`);
}

export async function deleteAssistantConversation(id: string): Promise<void> {
  await apiFetch(`/ai/conversations/${encodeURIComponent(id)}`, { method: "DELETE" }, { quiet: true });
}

export async function deleteAllAssistantConversations(): Promise<number> {
  const res = await apiFetch<{ deleted: number }>("/ai/conversations", { method: "DELETE" }, { quiet: true });
  return res.deleted;
}

export async function sendAssistantMessage(
  conversationId: string,
  message: string,
  clientMessageId: string,
  page?: string,
  cart?: JoeCartContext,
): Promise<AssistantReply> {
  const body = { message, clientMessageId, page, context: cart?.length ? { cart } : undefined };
  return apiFetch(
    `/ai/conversations/${encodeURIComponent(conversationId)}/messages`,
    { method: "POST", body: JSON.stringify(body) },
    { quiet: true },
  );
}

/**
 * Voice input: upload one recording, get its words back. The audio goes to J-Eats only (the Gemini
 * key stays on the server) and is not kept. The words are never sent to Joe by this call.
 */
export async function transcribeAudio(
  audio: Blob,
  opts: { fileName: string; language: string; durationMs: number; signal?: AbortSignal },
): Promise<AssistantTranscript> {
  const form = new FormData();
  form.append("audio", audio, opts.fileName);
  form.append("language", opts.language);
  form.append("durationMs", String(Math.round(opts.durationMs)));
  return apiFetch("/ai/transcribe", { method: "POST", body: form, signal: opts.signal }, { quiet: true });
}

/** What Joe may know about the browser cart: item ids and quantities only (the server prices them). */
export type JoeCartContext = { itemId: string; quantity: number }[];

/** Joe 2.0: the greeting and chips for the page that is open. No AI call. */
export async function getAssistantHint(page: string, cart: JoeCartContext): Promise<AssistantHint> {
  const q = new URLSearchParams({ page });
  if (cart.length) q.set("cart", JSON.stringify(cart.slice(0, 10)));
  return apiFetch(`/ai/hint?${q.toString()}`);
}

/** The changes the order card can send; the server re-checks everything and returns the card re-quoted. */
export type AssistantActionChanges = {
  quantities?: Record<string, number>;
  fulfillment?: "pickup" | "delivery";
  slot?: string;
  payment?: "wallet" | "cash" | "card";
  addressId?: string | null;
  dropLocationId?: string | null;
  destination?: string | null;
  /** A campus building from quote.options.buildings. */
  building?: string;
  /** The phone's position; the server checks it is on campus and reachable, like checkout does. */
  currentLocation?: { lat: number; lng: number };
  date?: string;
  category?: string;
  description?: string;
};

export async function getAssistantAction(id: string): Promise<AssistantActionCard> {
  return apiFetch(`/ai/actions/${encodeURIComponent(id)}`);
}

export async function updateAssistantAction(id: string, changes: AssistantActionChanges): Promise<AssistantActionCard> {
  return apiFetch(`/ai/actions/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(changes) }, { quiet: true });
}

/** The user's own confirmation. Runs the normal J-Eats route as the user; the card comes back with the verified result. */
export async function confirmAssistantAction(id: string): Promise<AssistantActionCard> {
  return apiFetch(`/ai/actions/${encodeURIComponent(id)}/confirm`, { method: "POST" });
}

export async function cancelAssistantAction(id: string): Promise<AssistantActionCard> {
  return apiFetch(`/ai/actions/${encodeURIComponent(id)}/cancel`, { method: "POST" }, { quiet: true });
}

export async function getAssistantSuggestions(): Promise<string[]> {
  const res = await apiFetch<{ suggestions: string[] }>("/ai/suggestions");
  return res.suggestions;
}

export async function sendAssistantFeedback(messageId: string, rating: "up" | "down", comment?: string) {
  await apiFetch(
    `/ai/messages/${encodeURIComponent(messageId)}/feedback`,
    { method: "POST", body: JSON.stringify({ rating, comment }) },
    { quiet: true },
  );
}

export async function getAssistantUsage(range: "today" | "week" | "month" = "today"): Promise<AssistantUsage> {
  return apiFetch(`/admin/ai/usage?range=${range}`);
}

export async function setAssistantEnabled(enabled: boolean): Promise<{ enabled: boolean; updatedAt: string | null }> {
  return apiFetch("/admin/ai/settings", { method: "PATCH", body: JSON.stringify({ enabled }) });
}
