/**
 * The rider's location status for automatic assignment, shared between RiderPresence (which watches
 * the GPS) and RiderLocationNote (which tells the rider what is happening). Live mode only.
 */
export type RiderLocationState =
  | { kind: "off" }
  | { kind: "unsupported" }
  | { kind: "needs_permission" }
  | { kind: "denied" }
  | { kind: "unavailable" }
  | { kind: "waiting" }
  | { kind: "sharing"; at: number; accuracyM: number }
  | { kind: "not_used"; reason: string; at: number; accuracyM: number }
  | { kind: "stale"; lastAt: number | null };

/** The server only offers jobs to riders whose last position is fresher than this (dispatch_presence_fresh_s). */
export const FRESH_MS = 120_000;

let state: RiderLocationState = { kind: "off" };
const listeners = new Set<() => void>();

export const getRiderLocation = () => state;
export const getServerRiderLocation = (): RiderLocationState => ({ kind: "off" });

export function setRiderLocation(next: RiderLocationState) {
  state = next;
  listeners.forEach((l) => l());
}

export function subscribeRiderLocation(l: () => void) {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
}

/** Classify a geolocation error the way the rider needs to hear it. */
export function fromGeoError(code: number): RiderLocationState {
  if (code === 1) return { kind: "denied" };
  return { kind: "unavailable" };
}

/** What the server said about a fix it was sent. */
export function fromServerAnswer(answer: { used: boolean; reason?: string }, accuracyM: number, at: number): RiderLocationState {
  return answer.used ? { kind: "sharing", at, accuracyM } : { kind: "not_used", reason: answer.reason ?? "unknown", at, accuracyM };
}

/** A position older than FRESH_MS no longer counts for offers. */
export function withFreshness(s: RiderLocationState, now: number): RiderLocationState {
  if ((s.kind === "sharing" || s.kind === "not_used") && now - s.at > FRESH_MS) return { kind: "stale", lastAt: s.at };
  return s;
}
