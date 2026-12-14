"use client";

import { SecurityPanel } from "@/components/auth/SecurityPanel";
import { ProfilePhotoField } from "@/components/layout/ProfilePhotoField";
import { NotificationPreferencesCard } from "@/components/layout/NotificationPreferencesCard";
import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button, buttonClass } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { StatCard } from "@/components/ui/StatCard";
import { changePassword, updateProfile } from "@/lib/api/auth";
import { getMyVendor, getVendorStats, updateMyVendor } from "@/lib/api/cafeteria";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { useMounted } from "@/lib/hooks/useMounted";
import { useAuthStore } from "@/lib/stores/auth";
import Link from "next/link";
import { useState } from "react";

/** The cafeteria's own account: its counter details, the operator's sign-in, password and notifications. */
export default function CafeteriaProfilePage() {
  const mounted = useMounted();
  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const setSession = useAuthStore((s) => s.setSession);
  const { data: vendor } = useApi(getMyVendor);
  const { data: stats } = useApi(() => getVendorStats("month"), []);

  const [nameDraft, setName] = useState<string | null>(null);
  const [phoneDraft, setPhone] = useState<string | null>(null);
  const [locationDraft, setLocation] = useState<string | null>(null);
  const name = nameDraft ?? (mounted ? (user?.name ?? "") : "");
  const phone = phoneDraft ?? (mounted ? (user?.phone ?? "") : "");
  const location = locationDraft ?? vendor?.location ?? "";
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const profile = useAction();
  const counter = useAction();
  const password = useAction();

  async function saveProfile() {
    const next = await profile.run("save", () => updateProfile({ name, phone }), "Account details saved.");
    if (next && token && user) {
      setSession({ ...user, ...next }, token);
      setName(null);
      setPhone(null);
    }
  }

  async function saveLocation() {
    const v = await counter.run("loc", () => updateMyVendor({ location: location.trim() }), "Counter location saved. Customers see it on Explore Food.");
    if (v) setLocation(null);
  }

  async function savePassword() {
    const done = await password.run("password", () => changePassword(currentPassword, newPassword), "Password changed. You were signed out on your other devices.");
    if (done) {
      setSession(done.user, done.token);
      setCurrentPassword("");
      setNewPassword("");
    }
  }

  const open = vendor ? (vendor.acceptingOrders ?? vendor.openNow) : false;

  return (
    <div className="space-y-6">
      <PageIntro
        crumb="Cafeteria / Profile"
        title="Your cafeteria profile."
        subtitle="Where customers find your counter, who J Eats contacts, and your account security."
      />
      <div className="grid gap-4 md:grid-cols-3">
        <StatCard
          label="Food rating"
          value={stats?.reviewCount ? `${stats.rating.toFixed(1)} / 5` : "—"}
          hint={`${stats?.reviewCount ?? 0} customer reviews`}
        />
        <StatCard
          label="Cleanliness"
          value={stats?.cleanlinessRating ? `${stats.cleanlinessRating} / 5` : "—"}
          hint={`${stats?.cleanlinessCount ?? 0} customer ratings`}
        />
        <StatCard label="Completed orders · 30 days" value={String(stats?.completed ?? 0)} hint={`${stats?.cancelled ?? 0} cancelled in the same time`} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xl font-semibold">{vendor?.name ?? "Your cafeteria"}</p>
            {vendor && <Badge tone={open ? "soft" : "danger"}>{open ? "Taking orders" : "Closed"}</Badge>}
          </div>
          {vendor && (
            <p className="text-sm text-muted">
              Hours {vendor.opensAt} to {vendor.closesAt} ·{" "}
              <Link href="/cafeteria" className="text-brand">
                change on the Dashboard
              </Link>
            </p>
          )}
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              void saveLocation();
            }}
          >
            <label className="block text-sm font-semibold">
              Counter location
              <input
                className="field mt-1"
                maxLength={160}
                required
                value={location}
                placeholder="e.g. Ground floor, behind the Main Library"
                onChange={(e) => setLocation(e.target.value)}
              />
              <span className="mt-1 block text-xs font-normal text-muted">
                Shown to customers on Explore Food next to your cafeteria. Describe how to find the counter.
              </span>
            </label>
            <Button size="sm" type="submit" disabled={counter.busy === "loc" || !location.trim() || location.trim() === vendor?.location}>
              {counter.busy === "loc" ? "Saving…" : "Save location"}
            </Button>
          </form>
          {counter.message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{counter.message}</p>}
          {counter.error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{counter.error}</p>}
          <p className="text-xs text-muted">
            To change the cafeteria&apos;s name, contact the J Eats admin team (
            <a href="mailto:hello@jeats.lk" className="text-brand">
              hello@jeats.lk
            </a>
            ).
          </p>
        </Card>
        <Card className="space-y-3">
          <p className="font-semibold">Operator account</p>
          <ProfilePhotoField fallback="C" className="rounded-xl bg-surface-2 p-4">
            <p className="truncate font-display text-lg font-bold">{mounted ? user?.name : ""}</p>
            <p className="truncate text-sm text-muted">
              {mounted ? user?.email : ""}
              {mounted && user?.campusId ? ` · username ${user.campusId}` : ""}
            </p>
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
              <span className="mt-1 block text-xs font-normal text-muted">Only J Eats support sees it, to reach you about orders and payouts.</span>
            </label>
            <Button size="sm" type="submit" disabled={profile.busy === "save" || !name.trim()}>
              {profile.busy === "save" ? "Saving…" : "Save account"}
            </Button>
          </form>
          {profile.message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{profile.message}</p>}
          {profile.error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{profile.error}</p>}
        </Card>
        <Card>
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              void savePassword();
            }}
          >
            <p className="font-semibold">Change password</p>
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
            <Button size="sm" variant="soft" type="submit" disabled={password.busy === "password"}>
              {password.busy === "password" ? "Saving…" : "Change password"}
            </Button>
            {password.message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{password.message}</p>}
            {password.error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{password.error}</p>}
          </form>
        </Card>
        <Card className="space-y-2">
          <p className="font-semibold">Shortcuts</p>
          <p className="text-sm text-muted">What customers see comes from your menu, stock and hours.</p>
          <div className="flex flex-wrap gap-2">
            <Link href="/cafeteria/menu" className={buttonClass({ variant: "soft", size: "sm" })}>Menu & stock</Link>
            <Link href="/cafeteria/reviews" className={buttonClass({ variant: "outline", size: "sm" })}>Reviews</Link>
            <Link href="/cafeteria/earnings" className={buttonClass({ variant: "outline", size: "sm" })}>Earnings</Link>
          </div>
        </Card>
      </div>
      <SecurityPanel />
      <NotificationPreferencesCard />
    </div>
  );
}
