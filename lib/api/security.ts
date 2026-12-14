/**
 * Account security (Campus Shield): device sessions and re-authentication.
 * Backend: backend/routes/auth.py, backend/sessions.py.
 *
 * In the browser demo (mock mode) there is one session, this browser, and re-authentication
 * accepts any password of 6+ characters, like the demo sign-in.
 */
import { ApiError, apiFetch, isLive } from "./client";
import { delay } from "../utils";

export type DeviceSession = {
  id: string;
  /** "Chrome on Android": browser and system only, never the full User-Agent or the token. */
  device: string;
  /** A coarse network such as 203.0.113.x, or null. */
  network: string | null;
  createdAt: string;
  lastSeenAt: string;
  expiresAt: string;
  current: boolean;
  /** This session passed two-step verification. */
  mfa: boolean;
};

const DEMO_SESSION_STARTED = new Date().toISOString();

function demoSession(): DeviceSession {
  const ua = typeof navigator === "undefined" ? "" : navigator.userAgent;
  const browser = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "Browser";
  const system = /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Windows/.test(ua) ? "Windows" : /Mac OS X/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "";
  return {
    id: "demo-session",
    device: system ? `${browser} on ${system}` : browser,
    network: null,
    createdAt: DEMO_SESSION_STARTED,
    lastSeenAt: new Date().toISOString(),
    expiresAt: new Date(Date.now() + 8 * 3600_000).toISOString(),
    current: true,
    mfa: false,
  };
}

export async function listSessions(): Promise<DeviceSession[]> {
  if (!isLive("auth")) {
    await delay(80);
    return [demoSession()];
  }
  return apiFetch("/auth/sessions");
}

export async function endSession(id: string): Promise<void> {
  if (!isLive("auth")) return;
  await apiFetch(`/auth/sessions/${encodeURIComponent(id)}`, { method: "DELETE" });
}

export async function endOtherSessions(): Promise<DeviceSession[]> {
  if (!isLive("auth")) return [demoSession()];
  return apiFetch("/auth/sessions/revoke-others", { method: "POST" });
}

export async function logoutEverywhere(): Promise<void> {
  if (!isLive("auth")) return;
  await apiFetch("/auth/logout-all", { method: "POST" });
}

/** Confirm it's you before a sensitive action. `code` is the MFA code once two-step verification is on. */
export async function reauthenticate(password: string, code?: string): Promise<{ ok: boolean; validMinutes: number }> {
  if (!isLive("auth")) {
    await delay(120);
    if (password.length < 6) throw new ApiError(400, "That password is not correct.");
    return { ok: true, validMinutes: 10 };
  }
  return apiFetch("/auth/reauth", { method: "POST", body: JSON.stringify({ password, ...(code ? { code } : {}) }) }, { quiet: true });
}
