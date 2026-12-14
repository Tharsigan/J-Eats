"use client";

import { SecurityPanel } from "@/components/auth/SecurityPanel";
import { NotificationPreferencesCard } from "@/components/layout/NotificationPreferencesCard";
import { PageIntro } from "@/components/layout/PageIntro";
import { ProfilePhotoField } from "@/components/layout/ProfilePhotoField";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Panel } from "@/components/ui/Panel";
import { changePassword, updateProfile } from "@/lib/api/auth";
import { useAction } from "@/lib/hooks/useApi";
import { useMounted } from "@/lib/hooks/useMounted";
import { useAuthStore } from "@/lib/stores/auth";
import { LockKeyhole, UserRound } from "lucide-react";
import { useState } from "react";

/** The administrator's own account: profile picture, name, contact number, password and notifications. */
export default function AdminProfilePage() {
  const mounted = useMounted();
  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const setSession = useAuthStore((s) => s.setSession);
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

  return (
    <div className="space-y-6">
      <PageIntro crumb="Admin / Profile" title="Your admin profile." subtitle="Your profile picture, contact details and account security." />
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel title="Account details" icon={UserRound}>
          <ProfilePhotoField fallback="A" className="mb-5 rounded-xl bg-surface-2 p-4">
            <div className="flex flex-wrap items-center gap-2">
              <p className="truncate font-display text-lg font-bold">{mounted ? user?.name : ""}</p>
              <Badge tone="soft" dot>Administrator</Badge>
            </div>
            <p className="truncate text-sm text-muted">{mounted ? user?.email : ""}</p>
          </ProfilePhotoField>
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              void saveProfile();
            }}
          >
            <label className="block text-sm font-semibold">
              Display name
              <input className="field mt-1" value={name} required maxLength={120} onChange={(e) => setName(e.target.value)} />
            </label>
            <label className="block text-sm font-semibold">
              Contact number
              <input className="field mt-1" inputMode="tel" maxLength={20} value={phone} placeholder="011 234 5678" onChange={(e) => setPhone(e.target.value)} />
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
                minLength={8}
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
      <SecurityPanel />
      <NotificationPreferencesCard />
    </div>
  );
}
