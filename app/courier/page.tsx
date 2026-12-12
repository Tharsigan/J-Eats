"use client";

import { JobCard } from "@/components/orders/JobCard";
import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button, buttonClass } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { isLive } from "@/lib/api/client";
import { jobDistanceText } from "@/lib/api/tracking";
import { StatCard } from "@/components/ui/StatCard";
import { RiderPhoneCard } from "@/components/tracking/RiderPhoneCard";
import { acceptJob, declineJob, getOnline, getRiderStats, listJobs, setOnline } from "@/lib/api/courier";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { useAuthStore } from "@/lib/stores/auth";
import { formatRs, formatWhen } from "@/lib/utils";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMounted } from "@/lib/hooks/useMounted";
import { CampusWorldMap } from "@/components/map/CampusWorldMap";
import { listVendors } from "@/lib/api/menu";
import { trackingAvailable } from "@/lib/api/tracking";
import { CAMPUS_PLACES } from "@/lib/campus-map/places";
import { ArrowRight, Map as MapIcon } from "lucide-react";
import { useMemo } from "react";

export default function CourierHome() {
  const router = useRouter();
  const user = useAuthStore((s) => s.user);
  const mounted = useMounted();
  const { data: jobs } = useApi(listJobs);
  const { data: online } = useApi(getOnline);
  const { data: stats } = useApi(getRiderStats);
  const { data: vendors } = useApi(listVendors, [], 60_000);
  const mapPlaces = useMemo(
    () => CAMPUS_PLACES.filter((p) => p.category !== "canteen" || !vendors || vendors.some((v) => v.id === p.vendorId)),
    [vendors],
  );
  const openCanteens = (vendors ?? []).filter((v) => v.openNow);
  const { busy, error, message, run } = useAction();
  const first = mounted ? (user?.name?.split(" ")[0] ?? "rider") : "";

  const open = (jobs ?? []).filter((j) => j.status === "open");
  const active = (jobs ?? []).find((j) => j.courierId === user?.id && (j.status === "accepted" || j.status === "picked"));

  async function take(id: string) {
    const job = await run(id, () => acceptJob(id), (j) => `Job accepted · head to ${j?.from ?? "pickup"}.`);
    if (job) router.push("/courier/navigate");
  }

  return (
    <div>
      <PageIntro
        crumb="Rider / Dashboard & Delivery Jobs"
        title={`Ready for a campus run, ${first}?`}
        subtitle="Approved rider · Eligible jobs near your campus pickup zone."
      />
      <div className="mb-6 flex flex-wrap gap-2">
        <Badge tone="soft">Verification approved</Badge>
        <Button size="sm" variant={online !== false ? "primary" : "outline"} onClick={() => void run("on", () => setOnline(true), "You're online. New jobs will appear here.")}>
          Online{online !== false ? " · selected" : ""}
        </Button>
        <Button size="sm" variant={online === false ? "primary" : "outline"} onClick={() => void run("off", () => setOnline(false), "You're offline. You won't receive new jobs.")}>
          Offline{online === false ? " · selected" : ""}
        </Button>
      </div>
      <div className="mb-6">
        <RiderPhoneCard highlight={error.toLowerCase().includes("mobile number")} />
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        <StatCard label="Today's earnings" value={formatRs(stats?.today ?? 0)} hint={`${stats?.todayCount ?? 0} completed deliveries today`} />
        <StatCard
          label="Active delivery"
          value={active ? "1" : "0"}
          hint={active ? `${active.orderId} · ${formatRs(active.payout)} on completion` : "Accept a job to start"}
        />
        <StatCard label="This week" value={formatRs(stats?.week ?? 0)} hint={`${stats?.weekCount ?? 0} completed deliveries`} />
      </div>
      <p className="note-ok mt-4 rounded-xl px-3 py-2 text-sm">
        {isLive("courier")
          ? "Jobs open while the kitchen prepares a delivery order, so you can head over before it's ready. One active delivery at a time."
          : "Jobs open when a kitchen marks a delivery order ready. One active delivery at a time."}
        {trackingAvailable() ? " Share your live location from the active delivery so the customer can follow you." : ""}
      </p>
      {error && <p className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{error}</p>}
      {message && <p className="note-ok mt-3 rounded-xl px-3 py-2 text-sm">{message}</p>}
      <div className="mt-6 grid gap-4 lg:grid-cols-2">
        {online === false && (
          <Card>
            <h2 className="text-lg font-bold">You&apos;re offline</h2>
            <p className="mt-2 text-sm text-muted">Go online to see delivery jobs near you.</p>
          </Card>
        )}
        {online !== false && open.length === 0 && (
          <Card>
            <h2 className="text-lg font-bold">No open jobs right now</h2>
            <p className="mt-2 text-sm text-muted">New jobs appear here by themselves as cafeterias take delivery orders.</p>
          </Card>
        )}
        {open.slice(0, 4).map((j) => (
          <JobCard
            key={j.id}
            job={j}
            busy={busy === j.id}
            blocked={Boolean(active)}
            onAccept={() => void take(j.id)}
            onDecline={() => void run(`d${j.id}`, () => declineJob(j.id), "Job declined. It stays available for other riders.")}
          />
        ))}
        <Card>
          <h2 className="text-lg font-bold">Active delivery{active ? ` · ${active.orderId}` : ""}</h2>
          {active ? (
            <>
              <Badge tone="soft" className="mt-2">
                {active.status === "picked" ? "Out for Delivery" : "Head to the counter"}
              </Badge>
              <p className="mt-3 font-semibold">
                {active.from} → {active.to}
              </p>
              <p className="text-sm text-muted">
                {jobDistanceText(active.distanceM, isLive("courier"))} · {formatRs(active.payout)} on completion
              </p>
              <Link href="/courier/navigate" className={buttonClass({ className: "mt-4" })}>Open active delivery →</Link>
            </>
          ) : (
            <p className="mt-2 text-sm text-muted">No active delivery. Accept a job to get started.</p>
          )}
        </Card>
        <Card>
          <h2 className="text-lg font-bold">Recent deliveries</h2>
          <div className="-mx-1 overflow-x-auto px-1">
          <table className="mt-3 w-full text-left text-sm">
            <thead className="text-muted">
              <tr>
                <th className="py-2 font-medium">Reference</th>
                <th className="font-medium">Outcome</th>
                <th className="font-medium">Earnings</th>
              </tr>
            </thead>
            <tbody>
              {(stats?.history ?? []).length === 0 && (
                <tr>
                  <td colSpan={3} className="py-2 text-muted">
                    No deliveries yet.
                  </td>
                </tr>
              )}
              {(stats?.history ?? []).slice(0, 6).map((j) => {
                const declined = j.courierId !== user?.id;
                return (
                  <tr key={j.id} className="border-t border-border">
                    <td className="py-2 font-semibold">{j.orderId ?? j.id}</td>
                    <td>
                      {declined
                        ? "Declined"
                        : j.status === "delivered"
                          ? `Delivered · ${formatWhen(j.completedAt)}`
                          : j.status === "cancelled"
                            ? "Cancelled by kitchen"
                            : j.status === "picked"
                              ? "Out for delivery"
                              : "Accepted"}
                    </td>
                    <td>{j.status === "delivered" && !declined ? formatRs(j.payout) : "Rs. 0"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          </div>
        </Card>
      </div>
      <section className="mt-8" aria-labelledby="campus-map">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 id="campus-map" className="text-lg font-bold">Campus map</h2>
            <p className="text-sm text-muted">
              {vendors ? `${openCanteens.length} of ${vendors.length} canteens open now` : "Canteens and buildings you deliver between"}
            </p>
          </div>
          <Link href="/courier/map" className="text-sm font-semibold text-brand">
            See all canteens →
          </Link>
        </div>
        <div className="relative aspect-[8/3] overflow-hidden rounded-2xl bg-[#5f9a4f] shadow-[var(--shadow)] sm:aspect-[4/1]">
          <CampusWorldMap places={mapPlaces} preview />
          <Link href="/courier/map" aria-label="Open the campus map" className="group absolute inset-0 z-10 rounded-2xl outline-none focus-visible:ring-4 focus-visible:ring-[var(--focus)]">
            <span className="absolute bottom-3 right-3 hidden items-center gap-2 rounded-full bg-white px-4 py-2.5 text-sm font-semibold text-navy shadow-[var(--shadow-raised)] transition-transform group-hover:-translate-y-0.5 sm:inline-flex">
              <MapIcon aria-hidden className="h-4 w-4 text-brand" />
              Open campus map
              <ArrowRight aria-hidden className="h-4 w-4" />
            </span>
          </Link>
        </div>
      </section>
    </div>
  );
}
