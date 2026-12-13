"use client";

import { JobCard } from "@/components/orders/JobCard";
import { DashboardHero, HeroToggle } from "@/components/ui/DashboardHero";
import { EmptyState, Panel } from "@/components/ui/Panel";
import { Badge } from "@/components/ui/Badge";
import { buttonClass } from "@/components/ui/Button";
import { isLive } from "@/lib/api/client";
import { jobDistanceText } from "@/lib/api/tracking";
import { RiderPhoneCard } from "@/components/tracking/RiderPhoneCard";
import { RiderLocationNote } from "@/components/courier/RiderLocationNote";
import { acceptJob, declineJob, getDeliveries, getOnline, getRiderStats, listJobs, setOnline } from "@/lib/api/courier";
import { ActiveDeliveries } from "@/components/courier/ActiveDeliveries";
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
import { ArrowRight, BadgeCheck, Bike, CalendarDays, CircleCheck, CircleSlash, History, Map as MapIcon, Navigation, PowerOff, Wallet } from "lucide-react";
import { useMemo } from "react";

export default function CourierHome() {
  const router = useRouter();
  const user = useAuthStore((s) => s.user);
  const mounted = useMounted();
  const { data: jobs } = useApi(listJobs);
  const { data: online } = useApi(getOnline);
  const { data: stats } = useApi(getRiderStats);
  const { data: deliveries } = useApi(getDeliveries);
  const { data: vendors } = useApi(listVendors, [], 60_000);
  const mapPlaces = useMemo(
    () => CAMPUS_PLACES.filter((p) => p.category !== "canteen" || !vendors || vendors.some((v) => v.id === p.vendorId)),
    [vendors],
  );
  const openCanteens = (vendors ?? []).filter((v) => v.openNow);
  const { busy, error, message, run } = useAction();
  const first = mounted ? (user?.name?.split(" ")[0] ?? "rider") : "";

  const open = (jobs ?? []).filter((j) => j.status === "open");
  const mineActive = (jobs ?? []).filter((j) => j.courierId === user?.id && (j.status === "accepted" || j.status === "picked"));
  const active = mineActive[0];
  const capacity = deliveries?.capacity ?? 1;
  const full = mineActive.length >= capacity;

  async function take(id: string) {
    const job = await run(id, () => acceptJob(id), (j) => `Job accepted · head to ${j?.from ?? "pickup"}.`);
    if (job) router.push("/courier/navigate");
  }

  return (
    <div>
      <DashboardHero
        eyebrow="Rider dashboard"
        title={`Ready for a campus run${first ? `, ${first}` : ""}?`}
        subtitle="Approved rider · Eligible jobs near your campus pickup zone."
        actions={
          <div className="flex flex-col items-start gap-2 sm:items-end">
            <HeroToggle
              label="Availability"
              value={online === false ? "off" : "on"}
              options={[
                { value: "on", label: "Online" },
                { value: "off", label: "Offline", tone: "off" },
              ]}
              onChange={(v) =>
                void (v === "on"
                  ? run("on", () => setOnline(true), "You're online. New jobs will appear here.")
                  : run("off", () => setOnline(false), "You're offline. You won't receive new jobs."))
              }
            />
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-white/70">
              <BadgeCheck aria-hidden className="h-3.5 w-3.5 text-[#8fe3a8]" /> Verification approved
            </span>
          </div>
        }
        stats={[
          { label: "Today's earnings", value: formatRs(stats?.today ?? 0), hint: `${stats?.todayCount ?? 0} completed deliveries today`, icon: Wallet },
          {
            label: "Active deliveries",
            value: `${mineActive.length}/${capacity}`,
            hint: mineActive.length
              ? full
                ? "Full: finish a delivery to take another"
                : `${capacity - mineActive.length} more can be added`
              : "Accept a job to start",
            icon: Navigation,
          },
          { label: "This week", value: formatRs(stats?.week ?? 0), hint: `${stats?.weekCount ?? 0} completed deliveries`, icon: CalendarDays },
        ]}
      />
      <div className="mb-6 empty:hidden">
        <RiderPhoneCard highlight={error.toLowerCase().includes("mobile number")} />
      </div>
      <RiderLocationNote />
      {error && <p className="note-danger mb-4 rounded-xl px-3 py-2 text-sm">{error}</p>}
      {message && <p className="note-ok mb-4 rounded-xl px-3 py-2 text-sm">{message}</p>}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_23rem]">
        <section aria-labelledby="jobs" className="min-w-0">
          <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
            <div>
              <h2 id="jobs" className="font-display text-xl font-extrabold">
                Available jobs
                {online !== false && open.length > 0 && <span className="num ml-2 rounded-full bg-brand-soft px-2 py-0.5 align-middle text-xs font-bold text-brand">{open.length}</span>}
              </h2>
              <p className="mt-0.5 text-sm text-muted">
                {isLive("courier")
                  ? `Jobs open while the kitchen prepares a delivery order, so you can head over before it's ready. ${capacity > 1 ? `Hold up to ${capacity} deliveries at once; orders from the same counter go well together.` : "One active delivery at a time."}`
                  : `Jobs open when a kitchen marks a delivery order ready. ${capacity > 1 ? `Hold up to ${capacity} deliveries at once.` : "One active delivery at a time."}`}
                {trackingAvailable() ? " Share your live location from the active delivery so the customer can follow you." : ""}
              </p>
            </div>
            <Link href="/courier/jobs" className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand hover:underline">
              All delivery jobs <ArrowRight aria-hidden className="h-4 w-4" />
            </Link>
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            {online === false && (
              <div className="panel lg:col-span-2">
                <EmptyState icon={PowerOff} title="You're offline">
                  Go online to see delivery jobs near you.
                </EmptyState>
              </div>
            )}
            {online !== false && open.length === 0 && (
              <div className="panel lg:col-span-2">
                <EmptyState icon={Bike} title="No open jobs right now">
                  New jobs appear here by themselves as cafeterias take delivery orders.
                </EmptyState>
              </div>
            )}
            {online !== false &&
              open.slice(0, 4).map((j) => (
                <JobCard
                  key={j.id}
                  job={j}
                  busy={busy === j.id}
                  blocked={full}
                  onAccept={() => void take(j.id)}
                  onDecline={() => void run(`d${j.id}`, () => declineJob(j.id), "Job declined. It stays available for other riders.")}
                />
              ))}
          </div>
        </section>

        <div className="flex min-w-0 flex-col gap-6">
          <Panel
            title={mineActive.length > 1 ? `Active deliveries · ${mineActive.length}/${capacity}` : `Active delivery${active ? ` · ${active.orderId}` : ""}`}
            icon={Navigation}
          >
            {mineActive.length > 1 && deliveries ? (
              <>
                <ActiveDeliveries data={deliveries} compact />
                <Link href="/courier/navigate" className={buttonClass({ className: "mt-4 w-full" })}>
                  Open route and deliveries <ArrowRight aria-hidden className="h-4 w-4" />
                </Link>
              </>
            ) : active ? (
              <>
                <Badge tone="soft" dot>
                  {active.status === "picked" ? "Out for Delivery" : "Head to the counter"}
                </Badge>
                <ol className="relative mt-4 space-y-3 pl-5 text-sm before:absolute before:bottom-2 before:left-[5px] before:top-2 before:w-px before:bg-border-strong">
                  <li className="relative font-semibold">
                    <span aria-hidden className="absolute -left-5 top-1.5 h-[11px] w-[11px] rounded-full border-2 border-brand bg-surface" />
                    {active.from}
                  </li>
                  <li className="relative font-semibold">
                    <span aria-hidden className="absolute -left-5 top-1.5 h-[11px] w-[11px] rounded-full bg-blue" />
                    {active.to}
                  </li>
                </ol>
                <p className="mt-3 text-sm text-muted">
                  {jobDistanceText(active.distanceM, isLive("courier"))} · {formatRs(active.payout)} on completion
                </p>
                <Link href="/courier/navigate" className={buttonClass({ className: "mt-4 w-full" })}>
                  Open active delivery <ArrowRight aria-hidden className="h-4 w-4" />
                </Link>
              </>
            ) : (
              <EmptyState icon={Navigation} title="No active delivery" className="py-4">
                Accept a job to get started.
              </EmptyState>
            )}
          </Panel>

          <Panel title="Recent deliveries" icon={History} flush>
            {(stats?.history ?? []).length === 0 ? (
              <EmptyState title="No deliveries yet" className="py-6" />
            ) : (
              <ul className="divide-y divide-border">
                {(stats?.history ?? []).slice(0, 6).map((j) => {
                  const declined = j.courierId !== user?.id;
                  const delivered = j.status === "delivered" && !declined;
                  return (
                    <li key={j.id} className="flex items-center gap-3 px-5 py-3">
                      <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-full ${delivered ? "bg-brand-soft text-brand" : "bg-surface-2 text-subtle"}`}>
                        {delivered ? <CircleCheck aria-hidden className="h-4 w-4" /> : <CircleSlash aria-hidden className="h-4 w-4" />}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-semibold">{j.orderId ?? j.id}</span>
                        <span className="block truncate text-xs text-muted">
                          {declined
                            ? "Declined"
                            : j.status === "delivered"
                              ? `Delivered · ${formatWhen(j.completedAt)}`
                              : j.status === "cancelled"
                                ? "Cancelled by kitchen"
                                : j.status === "picked"
                                  ? "Out for delivery"
                                  : "Accepted"}
                        </span>
                      </span>
                      <span className={`num text-sm font-semibold ${delivered ? "text-brand" : "text-subtle"}`}>{delivered ? formatRs(j.payout) : "Rs. 0"}</span>
                    </li>
                  );
                })}
              </ul>
            )}
          </Panel>
        </div>
      </div>

      <section className="mt-8" aria-labelledby="campus-map">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 id="campus-map" className="font-display text-xl font-extrabold">Campus map</h2>
            <p className="text-sm text-muted">
              {vendors ? `${openCanteens.length} of ${vendors.length} canteens open now` : "Canteens and buildings you deliver between"}
            </p>
          </div>
          <Link href="/courier/map" className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand hover:underline">
            See all canteens <ArrowRight aria-hidden className="h-4 w-4" />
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
