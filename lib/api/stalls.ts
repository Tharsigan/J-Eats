import { readDb, writeDb } from "../mock-db/db";
import { addLedger, logEvent, walletFor, walletTxn } from "../mock-db/events";
import type { Stall } from "../types";
import { delay, formatRs } from "../utils";
import { ApiError, apiFetch, isLive, requireSession } from "./client";

export async function listStalls(): Promise<Stall[]> {
  if (!isLive("wallet")) {
    await delay(60);
    // Closed stalls (an admin switched them off, or past their closing date) are hidden.
    return readDb().stalls.filter((st) => mockAdminStall(st).open);
  }
  return apiFetch("/stalls");
}

/** Contribute to a faculty fundraising stall from the customer wallet (simulated). */
export async function supportStall(id: string, amount: number): Promise<Stall> {
  if (!isLive("wallet")) {
    await delay(250);
    const { userId } = requireSession();
    return writeDb((db) => {
      const stall = db.stalls.find((s) => s.id === id);
      if (!stall) throw new ApiError(404, "Stall not found.");
      if (!(amount >= 50)) throw new ApiError(400, "Minimum contribution is Rs. 50.");
      if (walletFor(db, userId).balance < amount) throw new ApiError(402, "Wallet balance is too low. Top up first.");
      const user = db.users.find((u) => u.id === userId);
      stall.raised += amount;
      walletTxn(db, userId, { label: `Stall support · ${stall.name}`, amount, type: "debit", kind: "donation", ref: stall.id });
      addLedger(db, { ref: stall.id.toUpperCase(), party: user?.name ?? "Customer", amount, type: "donation" });
      logEvent(db, "ok", `${user?.name} supported ${stall.name} with ${formatRs(amount)}`);
      return { ...stall };
    });
  }
  return apiFetch(`/stalls/${id}/support`, { method: "POST", body: JSON.stringify({ amount }) });
}

/** GET /admin/stalls: a stall with its donation totals, for the admin. */
export type AdminStall = Stall & {
  active: boolean;
  open: boolean;
  donationCount: number;
  donorCount: number;
  lastDonationAt?: string;
  createdAt?: string;
};

export type StallInput = { name: string; faculty: string; cause: string; goal: number; endsOn?: string | null; active?: boolean };

const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

function mockAdminStall(s: Stall & { active?: boolean }): AdminStall {
  const active = s.active ?? true;
  return { ...s, active, open: active && (!s.endsOn || s.endsOn >= todayIso()), donationCount: 0, donorCount: 0 };
}

/** Every stall, open or closed, with donation counts (admins). */
export async function listAdminStalls(): Promise<AdminStall[]> {
  if (!isLive("admin")) {
    await delay(60);
    return readDb().stalls.map(mockAdminStall);
  }
  return apiFetch("/admin/stalls");
}

export async function createStall(input: StallInput): Promise<AdminStall> {
  if (!isLive("admin")) {
    await delay(150);
    return writeDb((db) => {
      if (!input.name.trim() || !input.faculty.trim() || !input.cause.trim()) throw new ApiError(400, "Fill in the name, faculty and cause.");
      if (!(input.goal > 0)) throw new ApiError(400, "Goal must be more than Rs. 0.");
      const stall = { id: `st_${Date.now()}`, name: input.name.trim(), faculty: input.faculty.trim(), cause: input.cause.trim(),
        raised: 0, goal: input.goal, endsOn: input.endsOn || undefined, active: true };
      db.stalls.push(stall);
      return mockAdminStall(stall);
    });
  }
  return apiFetch("/admin/stalls", { method: "POST", body: JSON.stringify(input) });
}

/** Edit a stall; `active: false` closes it to new contributions. */
export async function updateStall(id: string, patch: Partial<StallInput>): Promise<AdminStall> {
  if (!isLive("admin")) {
    await delay(120);
    return writeDb((db) => {
      const stall = db.stalls.find((s) => s.id === id) as (Stall & { active?: boolean }) | undefined;
      if (!stall) throw new ApiError(404, "Stall not found.");
      Object.assign(stall, { ...patch, endsOn: patch.endsOn === null ? undefined : (patch.endsOn ?? stall.endsOn) });
      return mockAdminStall(stall);
    });
  }
  return apiFetch(`/admin/stalls/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(patch) });
}
