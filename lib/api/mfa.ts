/**
 * Two-step verification (Campus Shield, phase C). Backend: backend/routes/mfa.py, backend/mfa.py.
 *
 * Sign-in: after a correct password the API may answer with a challenge instead of a session.
 * `login()` hands that challenge to the MfaSignInDialog (registered with setMfaChallengeHandler),
 * which asks for the code, or walks admin and cafeteria accounts through setting it up, and only
 * then returns the real `{ user, token }`. Pages that call `login()` need no changes.
 *
 * The browser demo (mock mode) has no second step: every call here says so.
 */
import type { Role, User } from "../types";
import { ApiError, apiFetch, isLive } from "./client";

export type MfaMethod = "totp" | "email" | "sms";

export type MfaChallenge = {
  mfaRequired: true;
  /** Admin and cafeteria accounts without MFA: set it up now, before any session exists. */
  enrollRequired: boolean;
  challengeToken: string;
  methods: MfaMethod[];
  preferred: MfaMethod | null;
  /** A code was already sent this way. */
  codeSentTo: "email" | "sms" | null;
  recoveryAvailable: boolean;
  smsAvailable: boolean;
  /** Masked, e.g. m***@example.edu. */
  email: string;
  smsPhone: string | null;
  user: { name: string; role: Role };
};

export type SignedIn = { user: User; token: string };
export type MfaStatus = {
  enabled: boolean;
  methods: Record<MfaMethod, boolean>;
  preferred: MfaMethod | null;
  required: boolean;
  recoveryCodesLeft: number;
  email: string;
  smsPhone: string | null;
  smsAvailable: boolean;
};
export type TotpSetup = { secret: string; otpauthUri: string; qrSvg: string };

export function isChallenge(value: unknown): value is MfaChallenge {
  return !!value && typeof value === "object" && (value as { mfaRequired?: unknown }).mfaRequired === true;
}

type ChallengeHandler = (challenge: MfaChallenge) => Promise<SignedIn>;
let challengeHandler: ChallengeHandler | null = null;

export function setMfaChallengeHandler(handler: ChallengeHandler): () => void {
  challengeHandler = handler;
  return () => {
    if (challengeHandler === handler) challengeHandler = null;
  };
}

/** Finish a sign-in that needs a second step. Rejects if the person cancels. */
export function completeChallenge(challenge: MfaChallenge): Promise<SignedIn> {
  if (!challengeHandler) {
    return Promise.reject(new ApiError(401, "This account needs two-step verification. Reload the page and sign in again."));
  }
  return challengeHandler(challenge);
}

// ---------------------------------------------------------------- sign-in step (no session yet)
const post = <T,>(path: string, body: object) =>
  apiFetch<T>(path, { method: "POST", body: JSON.stringify(body) }, { quiet: true });

export const sendChallengeCode = (challengeToken: string, method: "email" | "sms") =>
  post<{ ok: boolean; sentTo: string }>("/auth/mfa/challenge/send", { challengeToken, method });

export const verifyChallenge = (challengeToken: string, method: MfaMethod | "recovery", code: string) =>
  post<SignedIn>("/auth/mfa/challenge/verify", { challengeToken, method, code });

export const enrollTotpAtSignIn = (challengeToken: string) => post<TotpSetup>("/auth/mfa/challenge/enroll/totp", { challengeToken });

export const enrollEmailAtSignIn = (challengeToken: string) =>
  post<{ ok: boolean; email: string }>("/auth/mfa/challenge/enroll/email", { challengeToken });

export const confirmEnrollAtSignIn = (challengeToken: string, method: "totp" | "email", code: string) =>
  post<SignedIn & { recoveryCodes: string[] }>("/auth/mfa/challenge/enroll/confirm", { challengeToken, method, code });

// ---------------------------------------------------------------- Profile > Security
const DEMO = "Two-step verification works when J Eats is connected to its server. The browser demo has no second step.";

function live() {
  if (!isLive("auth")) throw new ApiError(400, DEMO);
}

export async function getMfaStatus(): Promise<MfaStatus | null> {
  if (!isLive("auth")) return null;
  return apiFetch("/auth/mfa");
}

export async function startTotp(): Promise<TotpSetup & { setupId: string }> {
  live();
  return apiFetch("/auth/mfa/totp/start", { method: "POST" }, { quiet: true });
}

export async function startEmailCodes(): Promise<{ setupId: string }> {
  live();
  return apiFetch("/auth/mfa/email/start", { method: "POST" }, { quiet: true });
}

export async function startSmsCodes(phone: string): Promise<{ setupId: string }> {
  live();
  return apiFetch("/auth/mfa/sms/start", { method: "POST", body: JSON.stringify({ phone }) }, { quiet: true });
}

export async function confirmMethod(method: MfaMethod, setupId: string, code: string): Promise<{ status: MfaStatus; recoveryCodes?: string[] }> {
  live();
  return apiFetch(`/auth/mfa/${method}/confirm`, { method: "POST", body: JSON.stringify({ setupId, code }) });
}

export async function turnOffMethod(method: MfaMethod): Promise<MfaStatus> {
  live();
  return apiFetch(`/auth/mfa/${method}`, { method: "DELETE" });
}

export async function newRecoveryCodes(): Promise<{ recoveryCodes: string[] }> {
  live();
  return apiFetch("/auth/mfa/recovery-codes", { method: "POST" });
}

export async function setPreferredMethod(method: MfaMethod): Promise<MfaStatus> {
  live();
  return apiFetch("/auth/mfa/preferred", { method: "PUT", body: JSON.stringify({ method }) });
}

/** Admin: clear another account's two-step verification after checking who they are. */
export async function adminResetMfa(userId: string): Promise<{ ok: boolean }> {
  live();
  return apiFetch(`/admin/users/${encodeURIComponent(userId)}/mfa/reset`, { method: "POST" });
}

export const METHOD_LABEL: Record<MfaMethod | "recovery", string> = {
  totp: "Authenticator app",
  email: "Email code",
  sms: "Text message",
  recovery: "Recovery code",
};
