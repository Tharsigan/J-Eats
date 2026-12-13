"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button, buttonClass } from "@/components/ui/Button";
import { EmptyState, PillTabs } from "@/components/ui/Panel";
import { ArrowRight, Bike, CircleCheck, HandCoins, MapPin, Navigation, PowerOff, Store } from "lucide-react";
import { acceptJob, declineJob, getDeliveries, getOnline, listJobs, reportUnpaidFee } from "@/lib/api/courier";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { useAuthStore } from "@/lib/stores/auth";
import { formatRs, timeAgo } from "@/lib/utils";
import { isLive } from "@/lib/api/client";
import { jobDistanceText } from "@/lib/api/tracking";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

type JobTab = "Open" | "Mine" | "Completed";

export default function JobsPage() {
  const router = useRouter();
  const user = useAuthStore((s) => s.user);
  const { data: jobs, loading, reload } = useApi(listJobs);
  const { data: online } = useApi(getOnline);
  const { data: deliveries } = useApi(getDeliveries);
  const [tab, setTab] = useState<JobTab>("Open");
  const { busy, error, message, run } = useAction();

  const all = jobs ?? [];
  const mine = all.filter((j) => j.courierId === user?.id);
  const activeCount = mine.filter((j) => j.status === "accepted" || j.status === "picked").length;
  const capacity = deliveries?.capacity ?? 1;
  const hasActive = activeCount >= capacity;
  const rows =
    tab === "Open"
      ? all.filter((j) => j.status === "open")
      : tab === "Mine"
        ? mine.filter((j) => j.status === "accepted" || j.status === "picked")
        : mine.filter((j) => j.status === "delivered" || j.status === "cancelled");

  async function take(id: string) {
    const job = await run(id, () => acceptJob(id), "Job accepted.");
    if (job) router.push("/courier/navigate");
  }

  const counts = {
    Open: all.filter((j) => j.status === "open").length,
    Mine: mine.filter((j) => j.status === "accepted" || j.status === "picked").length,
    Completed: mine.filter((j) => j.status === "delivered" || j.status === "cancelled").length,
  };

  return (
    <div className="space-y-5">
      <PageIntro
        crumb="Rider / Delivery Jobs"
        title="Eligible jobs on your loop."
        subtitle={`${capacity > 1 ? `Hold up to ${capacity} deliveries at once (${activeCount}/${capacity} now).` : "Accept one assignment at a time."} Jobs taken by another rider disappear automatically.`}
      />
      {online === false && (
        <p className="note-warn flex flex-wrap items-center gap-2 rounded-xl px-4 py-3 text-sm">
          <PowerOff aria-hidden className="h-4 w-4" />
          You&apos;re offline, so no new jobs are shown.
          <Link href="/courier" className="font-semibold underline-offset-2 hover:underline">
            Go online →
          </Link>
        </p>
      )}
      <PillTabs
        label="Job lists"
        value={tab}
        onChange={setTab}
        options={[
          { value: "Open", label: "Open", count: counts.Open, icon: Bike },
          { value: "Mine", label: "Mine", count: counts.Mine, icon: Navigation },
          { value: "Completed", label: "Completed", count: counts.Completed, icon: CircleCheck },
        ]}
      />
      {error && <p className="note-danger rounded-xl px-3 py-2 text-sm">{error}</p>}
      {message && <p className="note-ok rounded-xl px-3 py-2 text-sm">{message}</p>}
      {loading && !jobs && (
        <div className="space-y-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <div key={i} className="skeleton h-28 rounded-2xl" />
          ))}
        </div>
      )}
      {!loading && rows.length === 0 && (
        <div className="panel">
          <EmptyState icon={tab === "Completed" ? CircleCheck : Bike} title="Nothing here yet">
            {tab === "Open" ? "New jobs appear here by themselves as cafeterias take delivery orders." : tab === "Mine" ? "Jobs you accept show here until they're delivered." : "Delivered and cancelled jobs land here."}
          </EmptyState>
        </div>
      )}
      <ul className="space-y-3">
        {rows.map((j) => (
          <li key={j.id} className="panel grid gap-4 p-4 sm:p-5 md:grid-cols-[minmax(0,1fr)_auto_auto] md:items-center">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-display text-base font-bold">{j.orderId ?? j.id}</span>
                <Badge dot tone={j.status === "open" ? "soft" : j.status === "delivered" ? "brand" : j.status === "cancelled" ? "danger" : "warn"}>
                  {j.status === "picked"
                    ? "Out for delivery"
                    : j.status === "open"
                      ? j.order?.status === "ready"
                        ? "Ready for pickup"
                        : "Being prepared"
                      : j.status.charAt(0).toUpperCase() + j.status.slice(1)}
                </Badge>
              </div>
              <p className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-semibold">
                <span className="inline-flex items-center gap-1.5"><Store aria-hidden className="h-4 w-4 text-brand" />{j.from}</span>
                <ArrowRight aria-hidden className="h-3.5 w-3.5 text-subtle" />
                <span className="inline-flex items-center gap-1.5"><MapPin aria-hidden className="h-4 w-4 text-blue" />{j.to}</span>
              </p>
              <p className="mt-1 text-[13px] text-muted">
                {jobDistanceText(j.distanceM, isLive("courier"))} · {j.items} item(s) · {timeAgo(j.completedAt ?? j.createdAt)}
              </p>
            </div>
            <div className="md:text-right">
              <p className="num font-display text-xl font-extrabold text-brand">{formatRs(j.payout)}</p>
              {j.cashFee && <p className="text-xs text-muted">your fee, in cash from the customer</p>}
              {j.foodAmount !== undefined && (
                <p className="text-xs text-muted">
                  Food {formatRs(j.foodAmount)} · {j.foodPaid ? "paid, don't collect" : "not paid yet"}
                </p>
              )}
              {!!j.compensation && <p className="text-xs font-semibold">Paid {formatRs(j.compensation)} for the cancel</p>}
            </div>
            <div className="flex flex-wrap gap-2 md:justify-end">
              {j.status === "open" ? (
                <>
                  <Button onClick={() => void take(j.id)} disabled={busy === j.id || hasActive} title={hasActive ? "You're at your delivery limit" : ""}>
                    Accept
                  </Button>
                  <Button variant="outline" onClick={() => void run(`d${j.id}`, () => declineJob(j.id), "Job declined.")}>
                    Decline
                  </Button>
                </>
              ) : j.status === "accepted" || j.status === "picked" ? (
                <Link href={`/courier/navigate?job=${encodeURIComponent(j.id)}`} className={buttonClass()}>Continue <ArrowRight aria-hidden className="h-4 w-4" /></Link>
              ) : j.status === "delivered" && j.cashFee && !j.feeClaim ? (
                <Button
                  variant="outline"
                  disabled={busy === `f${j.id}`}
                  title="Within 24 hours of delivery. A J Eats admin checks it and can move the fee from the customer's wallet to you."
                  onClick={() =>
                    void run(`f${j.id}`, () => reportUnpaidFee(j.id), "Reported. A J Eats admin will review it.").then((r) => r && reload())
                  }
                >
                  <HandCoins aria-hidden className="h-4 w-4" /> Customer didn&apos;t pay the fee
                </Button>
              ) : j.feeClaim ? (
                <Badge tone={j.feeClaim === "approved" ? "brand" : j.feeClaim === "rejected" ? "danger" : "warn"}>
                  Unpaid fee report · {j.feeClaim}
                </Badge>
              ) : (
                <Button variant="outline" disabled>
                  {j.status}
                </Button>
              )}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
