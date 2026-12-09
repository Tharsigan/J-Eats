/**
 * Joe, the J-Eats AI assistant. Joe always needs the live Flask API: the Gemini
 * key lives only on the server, so there is no browser mock. Without the API
 * (or with NEXT_PUBLIC_LIVE_FEATURES lacking "assistant" while mocks are on)
 * `joeAvailable()` is false and the launcher stays hidden.
 *
 * Chat writes use apiFetch's quiet mode: they don't refresh the rest of the app.
 */
import type {
  AssistantConversation,
  AssistantConversationSummary,
  AssistantReply,
  AssistantStatus,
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
): Promise<AssistantReply> {
  return apiFetch(
    `/ai/conversations/${encodeURIComponent(conversationId)}/messages`,
    { method: "POST", body: JSON.stringify({ message, clientMessageId, page }) },
    { quiet: true },
  );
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
