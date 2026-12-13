"use client";

import { PageIntro } from "@/components/layout/PageIntro";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { StatCard } from "@/components/ui/StatCard";
import { MessageSquare, Star, TriangleAlert } from "lucide-react";
import { getVendorStats, listMyMenu } from "@/lib/api/cafeteria";
import { listReviews } from "@/lib/api/menu";
import { useApi } from "@/lib/hooks/useApi";
import type { Review } from "@/lib/types";
import { timeAgo } from "@/lib/utils";
import Image from "next/image";
import { useState } from "react";

type Filter = "all" | "low" | "high";

function when(r: Review) {
  if (r.createdAt) return timeAgo(r.createdAt);
  return r.daysAgo === 0 ? "Today" : `${r.daysAgo} day${r.daysAgo === 1 ? "" : "s"} ago`;
}

/** Every customer review of this cafeteria's food, newest first, with a per-item summary. */
export default function CafeteriaReviewsPage() {
  const { data: menu } = useApi(listMyMenu);
  const { data: reviews, loading } = useApi(() => listReviews(), []);
  const { data: stats } = useApi(() => getVendorStats("month"), []);
  const [filter, setFilter] = useState<Filter>("all");
  const [itemId, setItemId] = useState("");

  const items = new Map((menu ?? []).map((m) => [m.id, m]));
  const mine = (reviews ?? []).filter((r) => items.has(r.itemId));
  const shown = mine
    .filter((r) => !itemId || r.itemId === itemId)
    .filter((r) => (filter === "low" ? r.rating <= 3 : filter === "high" ? r.rating >= 4 : true));
  const avg = mine.length ? mine.reduce((n, r) => n + r.rating, 0) / mine.length : 0;
  const perItem = [...items.values()]
    .map((m) => {
      const rs = mine.filter((r) => r.itemId === m.id);
      return { item: m, count: rs.length, avg: rs.length ? rs.reduce((n, r) => n + r.rating, 0) / rs.length : 0 };
    })
    .filter((x) => x.count > 0)
    .sort((a, b) => b.count - a.count);

  return (
    <div className="space-y-6">
      <PageIntro crumb="Cafeteria / Reviews" title="What customers say." subtitle="Reviews of your food, newest first. Low ratings are worth a look." />
      <div className="grid gap-4 md:grid-cols-3">
        <StatCard icon={Star} tone="warn" label="Average food rating" value={mine.length ? `${avg.toFixed(1)} / 5` : "—"} hint={`${mine.length} reviews`} />
        <StatCard icon={MessageSquare} tone="info"
          label="Cleanliness"
          value={stats?.cleanlinessRating ? `${stats.cleanlinessRating} / 5` : "—"}
          hint={`${stats?.cleanlinessCount ?? 0} ratings after orders`}
        />
        <StatCard icon={TriangleAlert} tone="danger" label="Needs attention" value={String(mine.filter((r) => r.rating <= 3).length)} hint="Reviews of 3 stars or fewer" />
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            {(
              [
                ["all", "All"],
                ["low", "3★ and below"],
                ["high", "4★ and above"],
              ] as const
            ).map(([id, label]) => (
              <Button key={id} size="sm" variant={filter === id ? "soft" : "outline"} onClick={() => setFilter(id)}>
                {label}
              </Button>
            ))}
            <select className="field h-9 max-w-56" aria-label="Filter by menu item" value={itemId} onChange={(e) => setItemId(e.target.value)}>
              <option value="">Every item</option>
              {perItem.map((x) => (
                <option key={x.item.id} value={x.item.id}>
                  {x.item.name} ({x.count})
                </option>
              ))}
            </select>
          </div>
          {loading && !reviews && <Card className="text-sm text-muted">Loading reviews…</Card>}
          {reviews && shown.length === 0 && (
            <Card className="text-sm text-muted">{mine.length ? "No reviews match." : "No reviews yet. Customers can review food after their order is completed."}</Card>
          )}
          {shown.map((r) => {
            const m = items.get(r.itemId);
            return (
              <Card key={r.id} className="flex gap-3">
                {m && (
                  <div className="relative h-12 w-12 shrink-0 overflow-hidden rounded-xl bg-surface-2">
                    <Image src={m.image} alt="" fill sizes="48px" className="object-cover" />
                  </div>
                )}
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-semibold">{m?.name}</p>
                    <Badge tone={r.rating <= 2 ? "danger" : r.rating === 3 ? "warn" : "soft"}>{r.rating}★</Badge>
                  </div>
                  <p className="mt-1 text-sm">{r.body || <span className="text-muted">No comment.</span>}</p>
                  <p className="mt-1 text-xs text-muted">
                    {r.author}
                    {r.verified ? " · verified order" : ""} · {when(r)}
                  </p>
                </div>
              </Card>
            );
          })}
        </div>
        <Card className="h-fit">
          <h2 className="font-bold">By item</h2>
          {perItem.length === 0 && <p className="mt-2 text-sm text-muted">No reviews yet.</p>}
          <ul className="mt-3 space-y-2 text-sm">
            {perItem.map((x) => (
              <li key={x.item.id} className="flex justify-between gap-2">
                <button type="button" className="text-left hover:text-brand" onClick={() => setItemId(x.item.id)}>
                  {x.item.name}
                </button>
                <span className="text-muted">
                  {x.avg.toFixed(1)}★ · {x.count}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}
