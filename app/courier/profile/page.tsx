"use client";

import { NotificationPreferencesCard } from "@/components/layout/NotificationPreferencesCard";
import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Panel";
import { Bike, LockKeyhole, Star, UserRound, Wallet } from "lucide-react";
import { StatCard } from "@/components/ui/StatCard";
import { changePassword, updateProfile } from "@/lib/api/auth";
import { getRiderStats } from "@/lib/api/courier";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { useMounted } from "@/lib/hooks/useMounted";
import { useAuthStore } from "@/lib/stores/auth";
import { formatRs } from "@/lib/utils";
import { useState } from "react";

/** The rider's own account: name, delivery mobile, password, notifications and a record of their runs. */
export default function CourierProfilePage() {
  const mounted = useMounted();
  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const setSession = useAuthStore((s) => s.setSession);
  const { data: stats } = useApi(getRiderStats);
  const [nameDraft, setName] = useState<string | null>(null);
  const [phoneDraft, setPhone] = useState<string | null>(null);
  const name = nameDraft ?? (mounted ? (user?.name ?? "") : "");
  const phone = phoneDraft ?? (mounted ? (user?.phone ?? "") : "");
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const profile = useAction();
  const password = useAction();

  async function saveProfile() {
    const next = await profile.run("save", () => updateProfile({ name, phone }), "Profile saved.");
    if (next && token && user) {
      setSession({ ...user, ...next }, token);
      setName(null);
      setPhone(null);
    }
  }

  async function savePassword() {
    const done = await password.run("password", () => changePassword(currentPassword, newPassword), "Password changed. You were signed out on your other devices.");
    if (done) {
      setSession(done.user, done.token);
      setCurrentPassword("");
      setNewPassword("");
    }
  }

  const delivered = (stats?.history ?? []).filter((j) => j.courierId === user?.id && j.status === "delivered").length;

  return (
    <div className="space-y-6">
      <PageIntro crumb="Rider / Profile" title="Your rider profile." subtitle="Your details, the mobile customers and J Eats support reach you on, and your account security." />
      <div className="grid gap-4 md:grid-cols-3">
        <StatCard
          icon={Star}
          tone="warn"
          label="Delivery rating"
          value={stats?.deliveryRating ? `${stats.deliveryRating} / 5` : "—"}
          hint={`${stats?.deliveryRatingCount ?? 0} customer ratings`}
        />
        <StatCard icon={Wallet} tone="brand" label="This week" value={formatRs(stats?.week ?? 0)} hint={`${stats?.weekCount ?? 0} completed deliveries`} />
        <StatCard icon={Bike} tone="info" label="Recent deliveries" value={String(delivered)} hint="Delivered runs in your recent history" />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Account details" icon={UserRound}>
          <div className="mb-5 flex items-center gap-4 rounded-xl bg-surface-2 p-4">
            <span className="grid h-14 w-14 shrink-0 place-items-center rounded-full bg-navy font-display text-lg font-bold text-on-navy">
              {(mounted ? user?.name ?? "" : "").split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]?.toUpperCase()).join("") || "R"}
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <p className="truncate font-display text-lg font-bold">{mounted ? user?.name : ""}</p>
                <Badge tone="soft" dot>Approved rider</Badge>
              </div>
              <p className="truncate text-sm text-muted">{mounted ? user?.email : ""}</p>
              <p className="text-xs text-muted">
                {mounted && user?.campusId ? `Campus ID ${user.campusId}` : ""}
                {mounted && user?.campusId && user?.idNumber ? " · " : ""}
                {mounted && user?.idNumber ? `NIC / Student ID ${user.idNumber}` : ""}
              </p>
            </div>
          </div>
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              void saveProfile();
            }}
          >
            <label className="block text-sm font-semibold">
              Display name
              <input className="field mt-1" value={name} required onChange={(e) => setName(e.target.value)} />
            </label>
            <label className="block text-sm font-semibold">
              Mobile for deliveries
              <input className="field mt-1" inputMode="tel" value={phone} placeholder="077 123 4567" onChange={(e) => setPhone(e.target.value)} />
              <span className="mt-1 block text-xs font-normal text-muted">
                Needed to accept jobs. Only the customer of a job you accept and J Eats support can see it. Sri Lankan mobiles only.
              </span>
            </label>
            <Button size="sm" type="submit" disabled={profile.busy === "save" || !name.trim()}>
              {profile.busy === "save" ? "Saving…" : "Save profile"}
            </Button>
          </form>
          {profile.message && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{profile.message}</p>}
          {profile.error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{profile.error}</p>}
        </Panel>
        <Panel title="Change password" description="Changing it signs you out on your other devices." icon={LockKeyhole}>
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              void savePassword();
            }}
          >
            <label className="block text-sm font-semibold">
              Current password
              <input className="field mt-1" type="password" required autoComplete="current-password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} />
            </label>
            <label className="block text-sm font-semibold">
              New password
              <input
                className="field mt-1"
                type="password"
                required
                minLength={6}
                maxLength={128}
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
              />
            </label>
            <Button size="sm" variant="outline" type="submit" disabled={password.busy === "password"}>
              {password.busy === "password" ? "Saving…" : "Change password"}
            </Button>
            {password.message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{password.message}</p>}
            {password.error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{password.error}</p>}
          </form>
        </Panel>
      </div>
      <NotificationPreferencesCard />
    </div>
  );
}
