"use client";

import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { getAssistantUsage, joeAvailable, setAssistantEnabled } from "@/lib/api/assistant";
import { useAction, useApi } from "@/lib/hooks/useApi";

/** Joe's usage and the kill switch on /admin/analytics. No message text is ever shown here. */
export function JoeUsageCard({ range }: { range: "today" | "week" | "month" }) {
  const live = joeAvailable();
  const { data: u, error, reload } = useApi(
    () => (live ? getAssistantUsage(range) : Promise.resolve(undefined)),
    [range, live],
    60_000,
  );
  const action = useAction();
  if (!live) return null;
  if (error) return <Card className="text-sm text-muted">Joe usage: {error}</Card>;
  if (!u) return <Card className="text-sm text-muted">Loading Joe usage…</Card>;
  const errors = Object.values(u.errors).reduce((a, b) => a + b, 0);
  const pct = (n: number, cap: number) => (cap ? Math.min(100, Math.round((n / cap) * 100)) : 0);
  const status = !u.configured
    ? "Off: no Gemini key on the server"
    : !u.adminEnabled
      ? "Switched off by an admin"
      : u.enabled
        ? "On"
        : "Off";
  const tools = Object.entries(u.tools);
  const limits: Array<[string, number, number]> = [
    ["Messages", u.today.messages, u.today.messageCap],
    ["Tokens", u.today.tokens, u.today.tokenCap],
  ];
  const gem = u.geminiCalls;
  const modes = Object.entries(u.byMode ?? {});
  const MODE_LABEL: Record<string, string> = {
    gemini: "Gemini",
    router: "answered without AI",
    cache: "from cache",
    fallback: "basic mode",
    basic: "basic mode",
  };
  const actions = Object.entries(u.actions ?? {});
  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm font-semibold">Joe, the AI assistant</p>
          <p className="text-xs text-muted">
            {status} · model {u.model}
          </p>
        </div>
        {u.configured && (
          <Button
            size="sm"
            variant={u.adminEnabled ? "outline" : "primary"}
            disabled={!!action.busy}
            onClick={async () => {
              const next = !u.adminEnabled;
              if (!next && !window.confirm("Switch Joe off for everyone? The rest of J-Eats keeps working.")) return;
              await action.run("toggle", () => setAssistantEnabled(next), next ? "Joe is on." : "Joe is off.");
              await reload();
            }}
          >
            {u.adminEnabled ? "Switch Joe off" : "Switch Joe on"}
          </Button>
        )}
      </div>
      {action.error && <p className="text-xs text-danger">{action.error}</p>}
      <div className="grid gap-3 text-sm sm:grid-cols-4">
        <div>
          <p className="text-xs text-muted">Messages</p>
          <p className="text-xl font-bold">{u.messages}</p>
          <p className="text-xs text-muted">{u.users} people</p>
        </div>
        <div>
          <p className="text-xs text-muted">Failed</p>
          <p className="text-xl font-bold">{errors}</p>
          <p className="text-xs text-muted">{u.byStatus.blocked ?? 0} refused by safety filters</p>
        </div>
        <div>
          <p className="text-xs text-muted">Response time</p>
          <p className="text-xl font-bold">{(u.latencyMs.p50 / 1000).toFixed(1)} s</p>
          <p className="text-xs text-muted">95% within {(u.latencyMs.p95 / 1000).toFixed(1)} s</p>
        </div>
        <div>
          <p className="text-xs text-muted">Tokens</p>
          <p className="text-xl font-bold">{(u.tokens.input + u.tokens.output).toLocaleString()}</p>
          <p className="text-xs text-muted">
            {u.costEstimate.priced ? `about US$${u.costEstimate.usd.toFixed(2)}` : "set AI_PRICE_* for a cost estimate"}
          </p>
        </div>
      </div>
      <div className="space-y-2 text-xs">
        <p className="text-muted">Today&apos;s limits (reset at midnight, campus time)</p>
        {gem && (
          <div>
            <div className="flex justify-between">
              <span>Gemini calls (free tier, resets at midnight Pacific)</span>
              <span className="text-muted">
                {gem.callsToday.toLocaleString()} of {gem.callsPerDayLimit.toLocaleString()} · {gem.callsThisMinute}/
                {gem.callsPerMinuteLimit} this minute
                {gem.coolingDownSeconds > 0 && ` · paused ${gem.coolingDownSeconds} s after a rate limit`}
              </span>
            </div>
            <div className="mt-1 h-2 rounded-full bg-surface-2">
              <div className="h-2 rounded-full bg-brand" style={{ width: `${pct(gem.callsToday, gem.callsPerDayLimit)}%` }} />
            </div>
          </div>
        )}
        {limits.map(([label, n, cap]) => (
          <div key={label}>
            <div className="flex justify-between">
              <span>{label}</span>
              <span className="text-muted">
                {n.toLocaleString()} of {cap.toLocaleString()}
              </span>
            </div>
            <div className="mt-1 h-2 rounded-full bg-surface-2">
              <div className="h-2 rounded-full bg-brand" style={{ width: `${pct(n, cap)}%` }} />
            </div>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-x-6 gap-y-1 text-xs text-muted">
        <span>
          Feedback: {u.feedback.up} helpful · {u.feedback.down} not helpful
        </span>
        {modes.length > 0 && (
          <span>
            Answers: {modes.map(([m, n]) => `${n} ${MODE_LABEL[m] ?? m}`).join(", ")}
          </span>
        )}
        {actions.length > 0 && (
          <span>
            Actions:{" "}
            {actions
              .map(([kind, by]) => `${kind.replace("_", " ")} ${by.succeeded ?? 0} done of ${Object.values(by).reduce((a, b) => a + b, 0)}`)
              .join(", ")}
          </span>
        )}
        {tools.length > 0 && (
          <span>
            Most used:{" "}
            {tools
              .slice(0, 4)
              .map(([t, n]) => `${t} (${n})`)
              .join(", ")}
          </span>
        )}
      </div>
    </Card>
  );
}
