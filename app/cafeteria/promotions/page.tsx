"use client";

import { ImageCropField, type CroppedImage } from "@/components/events/ImageCropField";
import { PageIntro } from "@/components/layout/PageIntro";
import { campusDateTime, earliestCampusInput, fromCampusInput } from "@/components/promotions/time";
import { Badge, type BadgeTone } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState, Panel, PillTabs } from "@/components/ui/Panel";
import { SafeImage } from "@/components/ui/SafeImage";
import { listMyMenu } from "@/lib/api/cafeteria";
import {
  AD_IMAGE,
  FEATURED_IMAGE,
  getMyFeatured,
  listMyAds,
  MAX_FEATURED,
  requestAd,
  setFeatured,
  setFeaturedImage,
  withdrawAd,
  type AdDisplayStatus,
  type ExploreAd,
  type FeaturedFood,
} from "@/lib/api/promotions";
import { useAction, useApi } from "@/lib/hooks/useApi";
import { useAdImage } from "@/components/promotions/useAdImage";
import { cn, formatRs } from "@/lib/utils";
import { ArrowDown, ArrowUp, CalendarClock, ImagePlus, Loader2, Megaphone, Plus, Sparkles, Star, Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";

type Tab = "featured" | "ads";

/**
 * Two separate tools on one page:
 *  - Featured foods: up to 3 of your foods at the top of your canteen page (no approval).
 *  - Explore ads: ask for a 24-hour banner in Explore Foods (an admin approves it).
 */
export default function CafeteriaPromotionsPage() {
  const [tab, setTab] = useState<Tab>("featured");
  return (
    <div className="space-y-5">
      <PageIntro
        crumb="Cafeteria / Featured & Ads"
        title="Put your best food first."
        subtitle="Feature up to 3 foods on your canteen page, or ask for a 24-hour banner in Explore Foods."
      />
      <PillTabs
        label="Promotion type"
        value={tab}
        onChange={setTab}
        options={[
          { value: "featured", label: "Featured foods", icon: Star },
          { value: "ads", label: "Explore Foods ads", icon: Megaphone },
        ]}
      />
      {tab === "featured" ? <FeaturedManager /> : <AdsManager />}
    </div>
  );
}

// ======================================================================= featured foods
function FeaturedManager() {
  const featured = useApi(getMyFeatured);
  const menu = useApi(listMyMenu);
  const act = useAction();
  const [photoFor, setPhotoFor] = useState<FeaturedFood | null>(null);

  const items = featured.data?.items ?? [];
  const ids = items.map((f) => f.itemId);
  const max = featured.data?.max ?? MAX_FEATURED;
  const choices = (menu.data ?? []).filter((m) => !ids.includes(m.id));

  async function save(next: string[], msg: string) {
    const r = await act.run("save", () => setFeatured(next), msg);
    if (r) featured.setData(r);
  }

  function move(i: number, d: -1 | 1) {
    const next = ids.slice();
    [next[i], next[i + d]] = [next[i + d], next[i]];
    void save(next, "Order saved.");
  }

  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_22rem]">
      <Panel
        title={`Featured foods (${items.length}/${max})`}
        description="Shown above your menu on your canteen page, in this order. A food that becomes unavailable or sells out is hidden from customers until it's back."
        icon={Star}
      >
        {(featured.error || act.error) && (
          <p role="alert" className="note-danger mb-3 rounded-xl px-3 py-2 text-sm">{act.error || featured.error}</p>
        )}
        {act.message && <p role="status" className="note-ok mb-3 rounded-xl px-3 py-2 text-sm">{act.message}</p>}
        {featured.loading && !featured.data ? (
          <p className="flex items-center gap-2 text-sm text-muted"><Loader2 className="h-4 w-4 animate-spin" /> Loading…</p>
        ) : !items.length ? (
          <EmptyState icon={Sparkles} title="Nothing featured yet">Pick up to {max} foods from your menu.</EmptyState>
        ) : (
          <ol className="space-y-3">
            {items.map((f, i) => (
              <li key={f.itemId} className="flex gap-3 rounded-2xl border border-border p-3">
                <div className="relative w-28 shrink-0 overflow-hidden rounded-xl bg-surface-2" style={{ aspectRatio: "4 / 3" }}>
                  <SafeImage src={f.imageUrl} alt={f.item.name} fill sizes="112px" className="object-cover" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="font-semibold">{i + 1}. {f.item.name}</p>
                  <p className="num text-sm text-muted">{formatRs(f.item.price)}</p>
                  <div className="mt-1 flex flex-wrap gap-1.5">
                    {f.visible ? <Badge tone="soft">Showing</Badge> : (
                      <Badge tone="warn">Hidden: {f.hiddenReason === "sold_out" ? "sold out" : f.hiddenReason === "cafeteria_retired" ? "cafeteria closed" : "unavailable"}</Badge>
                    )}
                    <Badge tone="muted">{f.customImage ? "Own 4:3 photo" : "Menu photo"}</Badge>
                  </div>
                </div>
                <div className="flex shrink-0 flex-col items-end gap-1">
                  <div className="flex gap-1">
                    <Button size="sm" variant="ghost" aria-label={`Move ${f.item.name} up`} disabled={i === 0 || !!act.busy} onClick={() => move(i, -1)}><ArrowUp className="h-4 w-4" /></Button>
                    <Button size="sm" variant="ghost" aria-label={`Move ${f.item.name} down`} disabled={i === items.length - 1 || !!act.busy} onClick={() => move(i, 1)}><ArrowDown className="h-4 w-4" /></Button>
                    <Button size="sm" variant="ghost" aria-label={`Stop featuring ${f.item.name}`} disabled={!!act.busy}
                      onClick={() => void save(ids.filter((x) => x !== f.itemId), `${f.item.name} is no longer featured.`)}><X className="h-4 w-4" /></Button>
                  </div>
                  <Button size="sm" variant="outline" onClick={() => setPhotoFor(f)}><ImagePlus className="h-4 w-4" /> Photo</Button>
                </div>
              </li>
            ))}
          </ol>
        )}
      </Panel>

      <Panel title="Add a food" description={items.length >= max ? `You're featuring ${max} foods. Remove one to add another.` : "Only foods customers can order now can be added."} icon={Plus}>
        {menu.loading && !menu.data ? (
          <p className="flex items-center gap-2 text-sm text-muted"><Loader2 className="h-4 w-4 animate-spin" /> Loading your menu…</p>
        ) : menu.error ? (
          <p role="alert" className="note-danger rounded-xl px-3 py-2 text-sm">{menu.error}</p>
        ) : (
          <ul className="max-h-[28rem] space-y-1.5 overflow-y-auto pr-1">
            {choices.map((m) => {
              const orderable = m.available && !m.autoHidden && m.stock > 0;
              return (
                <li key={m.id} className="flex items-center gap-2 rounded-xl px-2 py-1.5 hover:bg-surface-2">
                  <div className="relative h-10 w-10 shrink-0 overflow-hidden rounded-lg bg-surface-2">
                    <SafeImage src={m.image} alt="" fill sizes="40px" className="object-cover" />
                  </div>
                  <div className="min-w-0 flex-1 text-sm">
                    <p className="truncate font-medium">{m.name}</p>
                    <p className="num text-xs text-muted">{formatRs(m.price)}{!orderable && " · not available now"}</p>
                  </div>
                  <Button size="sm" variant="soft" disabled={!orderable || items.length >= max || !!act.busy}
                    onClick={() => void save([...ids, m.id], `${m.name} is featured.`)}>Feature</Button>
                </li>
              );
            })}
            {!choices.length && <li className="text-sm text-muted">Every food on your menu is already featured.</li>}
          </ul>
        )}
      </Panel>

      {photoFor && (
        <FeaturedPhotoDialog food={photoFor} onClose={() => setPhotoFor(null)} onSaved={(r) => { featured.setData(r); setPhotoFor(null); }} />
      )}
    </div>
  );
}

function FeaturedPhotoDialog({ food, onClose, onSaved }: {
  food: FeaturedFood;
  onClose: () => void;
  onSaved: (r: Awaited<ReturnType<typeof getMyFeatured>>) => void;
}) {
  const [img, setImg] = useState<CroppedImage | null>(null);
  const act = useAction();
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-[#07101f]/55 sm:items-center sm:p-4" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={`Photo for ${food.item.name}`} onClick={(e) => e.stopPropagation()}
        className="max-h-[94vh] w-full overflow-y-auto rounded-t-2xl border border-border bg-surface p-5 shadow-[var(--shadow-raised)] sm:max-w-xl sm:rounded-2xl">
        <h2 className="font-display text-lg font-bold">Photo for {food.item.name}</h2>
        <p className="mt-1 text-sm text-muted">Optional. Without one, the food&apos;s menu photo is used.</p>
        <div className="mt-4">
          <ImageCropField id="featured-photo" label="Featured photo" value={img} onChange={setImg} spec={FEATURED_IMAGE} />
        </div>
        {act.error && <p role="alert" className="note-danger mt-3 rounded-xl px-3 py-2 text-sm">{act.error}</p>}
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          {food.customImage && (
            <Button variant="ghost" disabled={!!act.busy} onClick={async () => {
              const r = await act.run("remove", () => setFeaturedImage(food.itemId, null));
              if (r) onSaved(r);
            }}><Trash2 className="h-4 w-4" /> Use the menu photo</Button>
          )}
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button disabled={!img || !!act.busy} onClick={async () => {
            const r = await act.run("save", () => setFeaturedImage(food.itemId, img!.blob));
            if (r) onSaved(r);
          }}>{act.busy === "save" ? "Saving…" : "Save photo"}</Button>
        </div>
      </div>
    </div>
  );
}

// ======================================================================= Explore ads
const STATUS: Record<AdDisplayStatus, { label: string; tone: BadgeTone }> = {
  pending: { label: "Waiting for approval", tone: "warn" },
  approved: { label: "Approved", tone: "soft" },
  scheduled: { label: "Approved · scheduled", tone: "info" },
  live: { label: "Live now", tone: "brand" },
  expired: { label: "Finished", tone: "muted" },
  rejected: { label: "Not approved", tone: "danger" },
  withdrawn: { label: "Withdrawn", tone: "muted" },
};

function AdsManager() {
  const { data, loading, error, reload, setData } = useApi(listMyAds);
  const act = useAction();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [start, setStart] = useState("");
  const [img, setImg] = useState<CroppedImage | null>(null);
  const [preview, setPreview] = useState(false);

  const rules = data?.rules;
  const minStart = rules ? earliestCampusInput(rules.earliestStart) : "";
  const startValue = start || minStart;
  const startIso = fromCampusInput(startValue);
  const problems = useMemo(() => {
    const p: string[] = [];
    if (title.trim().length < 3) p.push("Add a title (3 to 80 characters).");
    if (description.trim().length < 10) p.push("Add a description (10 to 200 characters).");
    if (!startIso) p.push("Choose a start date and time.");
    else if (rules && new Date(startIso) < new Date(rules.earliestStart)) p.push("The start must be at least 24 hours from now.");
    if (!img) p.push(`Add a ${AD_IMAGE.label} image.`);
    return p;
  }, [title, description, startIso, img, rules]);

  async function submit() {
    const ad = await act.run("submit", () => requestAd({ title, description, startAt: startIso, image: img?.blob ?? null }),
      "Request sent. An admin will review it before it can show.");
    if (ad) {
      setTitle("");
      setDescription("");
      setImg(null);
      setStart("");
      setPreview(false);
      void reload();
    }
  }

  return (
    <div className="grid gap-5 xl:grid-cols-[1fr_24rem]">
      <Panel title="Request an Explore Foods ad" icon={Megaphone}
        description="Shows in the Explore Foods carousel for 24 hours from the approved start. Ask at least 24 hours ahead; one request a day; an admin approves every ad.">
        {rules && !rules.canSubmitToday ? (
          <p className="note-warn rounded-xl px-3 py-2 text-sm">You&apos;ve already sent an ad request today. You can send another tomorrow.</p>
        ) : (
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); if (!problems.length) void submit(); }}>
            <label className="block text-sm font-semibold">
              Title
              <input className="field mt-1" maxLength={rules?.titleMax ?? 80} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Kottu night: 20% off after 6 pm" />
            </label>
            <label className="block text-sm font-semibold">
              Description
              <textarea className="field mt-1 min-h-20" maxLength={rules?.descriptionMax ?? 200} value={description} onChange={(e) => setDescription(e.target.value)}
                placeholder="One or two lines customers will see under the title." />
              <span className="mt-1 block text-xs font-normal text-muted">{description.trim().length}/{rules?.descriptionMax ?? 200}</span>
            </label>
            <label className="block text-sm font-semibold">
              <span className="flex items-center gap-1.5"><CalendarClock className="h-4 w-4" /> Start (campus time)</span>
              <input type="datetime-local" className="field mt-1 sm:w-64" min={minStart} step={900} value={startValue} onChange={(e) => setStart(e.target.value)} />
              <span className="mt-1 block text-xs font-normal text-muted">
                {startIso ? `Shows ${campusDateTime(startIso)} to ${campusDateTime(new Date(new Date(startIso).getTime() + 86_400_000).toISOString())}, once approved.` : "At least 24 hours from now."}
              </span>
            </label>
            <ImageCropField id="ad-image" label="Ad image" value={img} onChange={setImg} spec={AD_IMAGE}
              hint={`Required · 16:9, ${AD_IMAGE.width} × ${AD_IMAGE.height} recommended · JPG, JPEG, PNG or WebP · max 5 MB`} />
            {act.error && <p role="alert" className="note-danger rounded-xl px-3 py-2 text-sm">{act.error}</p>}
            {act.message && <p role="status" className="note-ok rounded-xl px-3 py-2 text-sm">{act.message}</p>}
            {!!problems.length && (title || description || img) && (
              <ul className="list-disc pl-5 text-xs text-muted">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
            )}
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="outline" disabled={!img} onClick={() => setPreview((v) => !v)}>{preview ? "Hide preview" : "Preview"}</Button>
              <Button type="submit" disabled={!!problems.length || !!act.busy}>{act.busy ? "Sending…" : "Send for approval"}</Button>
            </div>
            {preview && img && (
              <AdPreview title={title || "Your title"} description={description || "Your description"} image={img.previewUrl} vendor="Your cafeteria" />
            )}
          </form>
        )}
      </Panel>

      <Panel title="Your requests" icon={CalendarClock} description="Pending and rejected ads never show to customers.">
        {error && <p role="alert" className="note-danger mb-2 rounded-xl px-3 py-2 text-sm">{error} <button type="button" className="underline" onClick={() => void reload()}>Retry</button></p>}
        {loading && !data ? (
          <p className="flex items-center gap-2 text-sm text-muted"><Loader2 className="h-4 w-4 animate-spin" /> Loading…</p>
        ) : !data?.ads.length ? (
          <EmptyState icon={Megaphone} title="No ad requests yet" />
        ) : (
          <ul className="space-y-3">
            {data.ads.map((a) => (
              <AdRow key={a.id} ad={a} busy={act.busy === a.id} onWithdraw={async () => {
                const r = await act.run(a.id, () => withdrawAd(a.id), "Request withdrawn.");
                if (r) setData({ ...data, ads: data.ads.map((x) => (x.id === r.id ? r : x)) });
              }} />
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}

function AdRow({ ad, busy, onWithdraw }: { ad: ExploreAd; busy: boolean; onWithdraw: () => void }) {
  const src = useAdImage(ad);
  const s = STATUS[ad.displayStatus];
  return (
    <li className="rounded-2xl border border-border p-3">
      <div className="relative overflow-hidden rounded-xl bg-surface-2" style={{ aspectRatio: "16 / 9" }}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {src && <img src={src} alt="" className="h-full w-full object-cover" />}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Badge tone={s.tone}>{s.label}</Badge>
      </div>
      <p className="mt-1 font-semibold">{ad.title}</p>
      <p className="text-xs text-muted">
        {ad.approvedStart ? `${campusDateTime(ad.approvedStart)} to ${campusDateTime(ad.approvedEnd)}` : `Asked for ${campusDateTime(ad.requestedStart)}`}
      </p>
      {ad.rejectReason && <p className="mt-1 rounded-lg bg-danger-soft px-2 py-1 text-xs text-danger">Reason: {ad.rejectReason}</p>}
      {ad.status === "pending" && (
        <Button size="sm" variant="ghost" className="mt-2" disabled={busy} onClick={onWithdraw}>{busy ? "Withdrawing…" : "Withdraw request"}</Button>
      )}
    </li>
  );
}

function AdPreview({ title, description, image, vendor }: { title: string; description: string; image: string; vendor: string }) {
  return (
    <div className="rounded-2xl border border-dashed border-border p-3">
      <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">Preview in Explore Foods</p>
      <div className={cn("relative overflow-hidden rounded-2xl bg-surface-2")} style={{ aspectRatio: "16 / 9" }}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={image} alt="" className="h-full w-full object-cover" />
        <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/75 to-transparent p-3 text-white">
          <p className="text-[11px] font-semibold uppercase tracking-wide opacity-80">Ad · {vendor}</p>
          <p className="font-display text-base font-bold leading-tight">{title}</p>
          <p className="line-clamp-2 text-xs opacity-90">{description}</p>
        </div>
      </div>
    </div>
  );
}
