"use client";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { createStall, listAdminStalls, updateStall } from "@/lib/api/stalls";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { formatRs } from "@/lib/utils";
import { useState } from "react";

/** Admin dashboard card: open, close and add faculty fundraising stalls. */
export function StallsAdmin() {
  const { data: stalls, reload } = useApi(listAdminStalls);
  const [name, setName] = useState("");
  const [faculty, setFaculty] = useState("");
  const [cause, setCause] = useState("");
  const [goal, setGoal] = useState("");
  const [endsOn, setEndsOn] = useState("");
  const { busy, error, message, run } = useAction();

  async function add() {
    const made = await run(
      "add",
      () => createStall({ name, faculty, cause, goal: Number(goal), endsOn: endsOn || null }),
      `${name} is open for contributions.`,
    );
    if (made) {
      setName("");
      setFaculty("");
      setCause("");
      setGoal("");
      setEndsOn("");
      void reload();
    }
  }

  async function toggle(id: string, active: boolean, label: string) {
    if (await run(id, () => updateStall(id, { active }), `${label} ${active ? "reopened" : "closed"}.`)) void reload();
  }

  return (
    <Card className="mt-4 space-y-3">
      <h2 className="text-lg font-bold">Fundraising stalls</h2>
      <div className="space-y-2">
        {(stalls ?? []).map((s) => (
          <div key={s.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border px-3 py-2">
            <div>
              <p className="text-sm font-semibold">
                {s.name} <span className="font-normal text-muted">· {s.faculty}</span>{" "}
                <Badge tone={s.open ? "soft" : "muted"} className="ml-1">{s.open ? "Open" : "Closed"}</Badge>
              </p>
              <p className="text-xs text-muted">
                {formatRs(s.raised)} of {formatRs(s.goal)} · {s.donationCount} contributions from {s.donorCount} people
                {s.endsOn ? ` · until ${s.endsOn}` : ""}
              </p>
            </div>
            <Button size="sm" variant="outline" disabled={busy === s.id} onClick={() => void toggle(s.id, !s.active, s.name)}>
              {s.active ? "Close" : "Reopen"}
            </Button>
          </div>
        ))}
      </div>
      <div className="grid gap-2 border-t border-border pt-3 sm:grid-cols-2">
        <input className="field" placeholder="Stall name" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        <input className="field" placeholder="Faculty" maxLength={120} value={faculty} onChange={(e) => setFaculty(e.target.value)} />
        <input className="field sm:col-span-2" placeholder="Cause" maxLength={255} value={cause} onChange={(e) => setCause(e.target.value)} />
        <input className="field" type="number" min={1} placeholder="Goal (Rs.)" value={goal} onChange={(e) => setGoal(e.target.value)} />
        <label className="flex items-center gap-2 text-sm text-muted">
          Closes on
          <input className="field" type="date" value={endsOn} onChange={(e) => setEndsOn(e.target.value)} />
        </label>
      </div>
      <Button size="sm" variant="soft" onClick={() => void add()}
        disabled={busy === "add" || !name.trim() || !faculty.trim() || !cause.trim() || !(Number(goal) > 0)}>
        Add stall
      </Button>
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
    </Card>
  );
}
