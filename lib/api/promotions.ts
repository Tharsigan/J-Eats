/**
 * Cafeteria promotions (backend/routes/promotions.py). Two separate systems:
 *  A. Explore Foods ads: a cafeteria asks, an admin approves, it shows for 24 hours.
 *  B. Featured foods: up to 3 of a cafeteria's own foods at the top of its page, no approval.
 * The browser demo keeps both in the demo database with the same rules.
 */
import { readDb, writeDb, type MockDb } from "../mock-db/db";
import { logEvent, notify, notifyVendor } from "../mock-db/events";
import type { MenuItem } from "../types";
import { delay, uid } from "../utils";
import { ApiError, apiFetch, apiFetchBlob, isLive, requireSession } from "./client";

export const AD_LEAD_HOURS = 24;
export const AD_DISPLAY_HOURS = 24;
export const AD_MAX_AHEAD_DAYS = 60;
export const AD_IMAGE = { ratio: 16 / 9, label: "16:9", width: 1200, height: 675, minWidth: 640, minHeight: 360 };
export const FEATURED_IMAGE = { ratio: 4 / 3, label: "4:3", width: 800, height: 600, minWidth: 400, minHeight: 300 };
export const PROMO_IMAGE_MAX_BYTES = 5 * 1024 * 1024;
export const MAX_FEATURED = 3;
/** The demo keeps images in the browser's storage, so they are kept small there. */
const DEMO_IMAGE_MAX_BYTES = 600 * 1024;

export type AdStatus = "pending" | "approved" | "rejected" | "withdrawn";
export type AdDisplayStatus = AdStatus | "scheduled" | "live" | "expired";

export type ExploreAd = {
  id: string;
  vendorId: string;
  vendorName?: string | null;
  title: string;
  description: string;
  /** Approved ads: a public URL. Others: fetch with adImageSrc (needs the owner's or an admin's sign-in). */
  imageUrl: string;
  requestedStart: string;
  approvedStart?: string | null;
  approvedEnd?: string | null;
  status: AdStatus;
  displayStatus: AdDisplayStatus;
  rejectReason?: string | null;
  createdAt?: string | null;
  reviewedAt?: string | null;
  reviewedBy?: string | null;
};

export type LiveAd = Pick<ExploreAd, "id" | "vendorId" | "vendorName" | "title" | "description" | "imageUrl" | "approvedStart" | "approvedEnd">;
export type LiveAds = { ads: LiveAd[]; nextChangeAt: string | null; serverTime: string };

export type AdRules = {
  leadHours: number;
  displayHours: number;
  maxAheadDays: number;
  earliestStart: string;
  canSubmitToday: boolean;
  titleMax: number;
  descriptionMax: number;
};

export type FeaturedFood = {
  position: number;
  itemId: string;
  item: MenuItem;
  imageUrl: string;
  customImage: boolean;
  /** Cafeteria view: false while it can't be ordered (customers don't see it then). */
  visible: boolean;
  hiddenReason: "unavailable" | "sold_out" | "cafeteria_retired" | null;
};

type DemoAd = ExploreAd & { requestDay: string; image: string };
type DemoFeatured = { itemId: string; image?: string };
type PromoDb = MockDb & { ads?: DemoAd[]; featured?: Record<string, DemoFeatured[]> };

// ------------------------------------------------------------------ demo helpers
function campusDay(ms = Date.now()) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Colombo", year: "numeric", month: "2-digit", day: "2-digit" }).format(ms);
}

function me(db: MockDb, role: "cafeteria" | "admin") {
  const { userId } = requireSession();
  const user = db.users.find((u) => u.id === userId);
  if (!user || user.role !== role) throw new ApiError(403, role === "admin" ? "Admin access only." : "Cafeteria access only.");
  if (role === "cafeteria" && !user.vendorId) throw new ApiError(404, "No cafeteria is linked to this account yet.");
  return user;
}

function displayStatus(a: Pick<ExploreAd, "status" | "approvedStart" | "approvedEnd">, now = Date.now()): AdDisplayStatus {
  if (a.status !== "approved") return a.status;
  if (now < new Date(a.approvedStart!).getTime()) return "scheduled";
  return now < new Date(a.approvedEnd!).getTime() ? "live" : "expired";
}

function demoAdOut(db: PromoDb, a: DemoAd): ExploreAd {
  const { requestDay: _d, image, ...rest } = a;
  void _d;
  return { ...rest, imageUrl: image, vendorName: db.vendors.find((v) => v.id === a.vendorId)?.name ?? null, displayStatus: displayStatus(a) };
}

async function blobToDataUrl(blob: Blob): Promise<string> {
  if (blob.size > DEMO_IMAGE_MAX_BYTES) throw new ApiError(400, "In the browser demo, images must be under 600 KB. Try a smaller photo.", undefined, undefined, "image");
  const buf = new Uint8Array(await blob.arrayBuffer());
  let bin = "";
  for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
  return `data:${blob.type || "image/jpeg"};base64,${btoa(bin)}`;
}

function checkImageBlob(blob: Blob | null | undefined) {
  if (!blob) throw new ApiError(400, `Add the ad's image (${AD_IMAGE.label}, ${AD_IMAGE.width} × ${AD_IMAGE.height} recommended).`, undefined, undefined, "image");
  if (!["image/jpeg", "image/png", "image/webp"].includes(blob.type)) throw new ApiError(400, "The image must be a JPG, JPEG, PNG or WebP file.", undefined, undefined, "image");
  if (blob.size > PROMO_IMAGE_MAX_BYTES) throw new ApiError(400, "The image must be 5 MB or smaller.", undefined, undefined, "image");
}

function cleanText(v: string, label: string, min: number, max: number, field: string) {
  const t = v.split(/\s+/).filter(Boolean).join(" ");
  if (t.length < min || t.length > max) throw new ApiError(400, `${label} must be ${min} to ${max} characters.`, undefined, undefined, field);
  return t;
}

// ------------------------------------------------------------------ System A: cafeteria
export async function listMyAds(): Promise<{ ads: ExploreAd[]; rules: AdRules }> {
  if (!isLive("cafeteria")) {
    await delay(100);
    const db = readDb() as PromoDb;
    const vendorId = me(db, "cafeteria").vendorId!;
    const mine = (db.ads ?? []).filter((a) => a.vendorId === vendorId).sort((a, b) => (b.createdAt ?? "").localeCompare(a.createdAt ?? ""));
    return {
      ads: mine.map((a) => demoAdOut(db, a)),
      rules: {
        leadHours: AD_LEAD_HOURS, displayHours: AD_DISPLAY_HOURS, maxAheadDays: AD_MAX_AHEAD_DAYS,
        earliestStart: new Date(Date.now() + AD_LEAD_HOURS * 3_600_000).toISOString(),
        canSubmitToday: !mine.some((a) => a.requestDay === campusDay()), titleMax: 80, descriptionMax: 200,
      },
    };
  }
  return apiFetch("/cafeteria/ads");
}

export async function requestAd(input: { title: string; description: string; startAt: string; image: Blob | null }): Promise<ExploreAd> {
  if (!isLive("cafeteria")) {
    await delay(200);
    const title = cleanText(input.title, "The title", 3, 80, "title");
    const description = cleanText(input.description, "The description", 10, 200, "description");
    const start = new Date(input.startAt).getTime();
    if (!Number.isFinite(start)) throw new ApiError(400, "Choose a valid start date and time.", undefined, undefined, "startAt");
    if (start < Date.now() + AD_LEAD_HOURS * 3_600_000) {
      throw new ApiError(400, "Ads must be requested at least 24 hours before they start. Choose a later start.", undefined, undefined, "startAt");
    }
    if (start > Date.now() + AD_MAX_AHEAD_DAYS * 86_400_000) throw new ApiError(400, `Choose a start within the next ${AD_MAX_AHEAD_DAYS} days.`, undefined, undefined, "startAt");
    checkImageBlob(input.image);
    const image = await blobToDataUrl(input.image!);
    return writeDb((raw) => {
      const db = raw as PromoDb;
      const user = me(db, "cafeteria");
      const day = campusDay();
      db.ads ??= [];
      if (db.ads.some((a) => a.vendorId === user.vendorId && a.requestDay === day)) {
        throw new ApiError(409, "You've already sent an ad request today. You can send another tomorrow.");
      }
      const ad: DemoAd = {
        id: uid("ad"), vendorId: user.vendorId!, title, description, imageUrl: "", image, requestDay: day,
        requestedStart: new Date(start).toISOString(), status: "pending", displayStatus: "pending", createdAt: new Date().toISOString(),
      };
      db.ads.push(ad);
      notify(db, { role: "admin" }, "Explore ad to review", `${db.vendors.find((v) => v.id === ad.vendorId)?.name ?? "A cafeteria"} asked to show “${title}” in Explore Foods.`, "/admin/ads");
      logEvent(db, "info", `Explore ad requested (${ad.id})`);
      return demoAdOut(db, ad);
    });
  }
  const form = new FormData();
  form.set("title", input.title);
  form.set("description", input.description);
  form.set("startAt", input.startAt);
  if (input.image) form.set("image", input.image, input.image.type === "image/png" ? "ad.png" : input.image.type === "image/webp" ? "ad.webp" : "ad.jpg");
  return apiFetch("/cafeteria/ads", { method: "POST", body: form });
}

export async function withdrawAd(id: string): Promise<ExploreAd> {
  if (!isLive("cafeteria")) {
    await delay(100);
    return writeDb((raw) => {
      const db = raw as PromoDb;
      const user = me(db, "cafeteria");
      const ad = (db.ads ?? []).find((a) => a.id === id && a.vendorId === user.vendorId);
      if (!ad) throw new ApiError(404, "Ad request not found.");
      if (ad.status !== "pending") throw new ApiError(409, "Only a request still waiting for review can be withdrawn.");
      ad.status = "withdrawn";
      return demoAdOut(db, ad);
    });
  }
  return apiFetch(`/cafeteria/ads/${encodeURIComponent(id)}/withdraw`, { method: "POST" });
}

/**
 * An <img> src for an ad. Approved ads are public; a pending or rejected one is fetched with the
 * signed-in cafeteria's or admin's token. Revoke a blob: URL when done with it.
 */
export async function adImageSrc(ad: Pick<ExploreAd, "imageUrl" | "status">): Promise<string> {
  if (!isLive("cafeteria") && !isLive("admin")) return ad.imageUrl;
  if (ad.imageUrl.startsWith("data:") || ad.status === "approved") return ad.imageUrl;
  return URL.createObjectURL(await apiFetchBlob(ad.imageUrl));
}

// ------------------------------------------------------------------ System A: admin
export async function listAdminAds(): Promise<ExploreAd[]> {
  if (!isLive("admin")) {
    await delay(100);
    const db = readDb() as PromoDb;
    me(db, "admin");
    return (db.ads ?? [])
      .slice()
      .sort((a, b) => Number(b.status === "pending") - Number(a.status === "pending") || a.requestedStart.localeCompare(b.requestedStart))
      .map((a) => demoAdOut(db, a));
  }
  return apiFetch("/admin/ads");
}

export async function approveAd(id: string, startAt?: string): Promise<ExploreAd> {
  if (!isLive("admin")) {
    await delay(150);
    return writeDb((raw) => {
      const db = raw as PromoDb;
      me(db, "admin");
      const ad = (db.ads ?? []).find((a) => a.id === id);
      if (!ad) throw new ApiError(404, "Ad request not found.");
      if (ad.status !== "pending") throw new ApiError(409, `This request is already ${ad.status}.`);
      const start = startAt ? new Date(startAt).getTime() : new Date(ad.requestedStart).getTime();
      if (!Number.isFinite(start)) throw new ApiError(400, "Choose a valid start time.", undefined, undefined, "startAt");
      if (start < Date.now() - 5 * 60_000) throw new ApiError(400, "The start time has passed. Choose a new start time to approve it.", undefined, undefined, "startAt");
      const end = start + AD_DISPLAY_HOURS * 3_600_000;
      const clash = (db.ads ?? []).find(
        (o) => o.id !== id && o.vendorId === ad.vendorId && o.status === "approved" &&
          new Date(o.approvedStart!).getTime() < end && new Date(o.approvedEnd!).getTime() > start,
      );
      if (clash) throw new ApiError(409, `This cafeteria already has an approved ad (“${clash.title}”) in that time. Choose another start time.`, undefined, undefined, "startAt");
      Object.assign(ad, { status: "approved", approvedStart: new Date(start).toISOString(), approvedEnd: new Date(end).toISOString(), reviewedAt: new Date().toISOString(), rejectReason: null });
      notifyVendor(db, ad.vendorId, "Explore ad approved", `“${ad.title}” shows in Explore Foods for 24 hours.`, "/cafeteria/promotions");
      return demoAdOut(db, ad);
    });
  }
  return apiFetch(`/admin/ads/${encodeURIComponent(id)}/approve`, { method: "POST", body: JSON.stringify(startAt ? { startAt } : {}) });
}

export async function rejectAd(id: string, reason: string): Promise<ExploreAd> {
  if (!isLive("admin")) {
    await delay(150);
    const why = reason.split(/\s+/).filter(Boolean).join(" ");
    if (why.length < 3 || why.length > 255) throw new ApiError(400, "Give the cafeteria a reason (3 to 255 characters).", undefined, undefined, "reason");
    return writeDb((raw) => {
      const db = raw as PromoDb;
      me(db, "admin");
      const ad = (db.ads ?? []).find((a) => a.id === id);
      if (!ad) throw new ApiError(404, "Ad request not found.");
      if (ad.status !== "pending") throw new ApiError(409, `This request is already ${ad.status}.`);
      Object.assign(ad, { status: "rejected", rejectReason: why, reviewedAt: new Date().toISOString() });
      notifyVendor(db, ad.vendorId, "Explore ad not approved", `“${ad.title}”: ${why}`, "/cafeteria/promotions");
      return demoAdOut(db, ad);
    });
  }
  return apiFetch(`/admin/ads/${encodeURIComponent(id)}/reject`, { method: "POST", body: JSON.stringify({ reason }) });
}

// ------------------------------------------------------------------ System A: customers
export async function listLiveAds(): Promise<LiveAds> {
  if (!isLive("menu")) {
    await delay(60);
    const db = readDb() as PromoDb;
    const now = Date.now();
    const approved = (db.ads ?? []).filter((a) => a.status === "approved");
    const ads = approved
      .filter((a) => displayStatus(a, now) === "live" && db.vendors.some((v) => v.id === a.vendorId))
      .sort((a, b) => a.approvedStart!.localeCompare(b.approvedStart!))
      .slice(0, 12)
      .map((a) => ({ id: a.id, vendorId: a.vendorId, vendorName: db.vendors.find((v) => v.id === a.vendorId)?.name ?? null,
        title: a.title, description: a.description, imageUrl: a.image, approvedStart: a.approvedStart, approvedEnd: a.approvedEnd }));
    const changes = approved.flatMap((a) => [a.approvedStart!, a.approvedEnd!]).filter((t) => new Date(t).getTime() > now).sort();
    return { ads, nextChangeAt: changes[0] ?? null, serverTime: new Date(now).toISOString() };
  }
  return apiFetch("/ads/live");
}

// ------------------------------------------------------------------ System B: featured foods
function demoFeatured(db: PromoDb, vendorId: string, publicView: boolean): FeaturedFood[] {
  const vendor = db.vendors.find((v) => v.id === vendorId);
  return (db.featured?.[vendorId] ?? [])
    .map((f, i): FeaturedFood | null => {
      const item = db.menu.find((m) => m.id === f.itemId && m.vendorId === vendorId);
      if (!item) return null;
      const why: FeaturedFood["hiddenReason"] = !vendor ? "cafeteria_retired" : !item.available ? "unavailable" : item.autoHidden || item.stock <= 0 ? "sold_out" : null;
      return { position: i + 1, itemId: item.id, item, imageUrl: f.image ?? item.image, customImage: Boolean(f.image), visible: !why, hiddenReason: why };
    })
    .filter((x): x is FeaturedFood => Boolean(x) && (!publicView || x!.visible));
}

/** What customers see on a cafeteria's page: its featured foods that can be ordered now. */
export async function listVendorFeatured(vendorId: string): Promise<FeaturedFood[]> {
  if (!isLive("menu")) {
    await delay(60);
    return demoFeatured(readDb() as PromoDb, vendorId, true);
  }
  return apiFetch(`/vendors/${encodeURIComponent(vendorId)}/featured`);
}

export async function getMyFeatured(): Promise<{ items: FeaturedFood[]; max: number }> {
  if (!isLive("cafeteria")) {
    await delay(80);
    const db = readDb() as PromoDb;
    return { items: demoFeatured(db, me(db, "cafeteria").vendorId!, false), max: MAX_FEATURED };
  }
  return apiFetch("/cafeteria/featured");
}

export async function setFeatured(itemIds: string[]): Promise<{ items: FeaturedFood[]; max: number }> {
  if (!isLive("cafeteria")) {
    await delay(120);
    if (itemIds.length > MAX_FEATURED) throw new ApiError(400, `Feature at most ${MAX_FEATURED} foods.`);
    if (new Set(itemIds).size !== itemIds.length) throw new ApiError(400, "Each food can be featured once.");
    return writeDb((raw) => {
      const db = raw as PromoDb;
      const vendorId = me(db, "cafeteria").vendorId!;
      for (const id of itemIds) {
        const item = db.menu.find((m) => m.id === id);
        if (!item || item.vendorId !== vendorId) throw new ApiError(404, "Only foods from your own menu can be featured.");
        if (!item.available || item.autoHidden || item.stock <= 0) {
          throw new ApiError(409, `${item.name} can't be featured while it is ${item.available ? "sold out" : "unavailable"}.`);
        }
      }
      const kept = new Map((db.featured?.[vendorId] ?? []).map((f) => [f.itemId, f.image]));
      db.featured = { ...(db.featured ?? {}), [vendorId]: itemIds.map((itemId) => ({ itemId, image: kept.get(itemId) })) };
      return { items: demoFeatured(db, vendorId, false), max: MAX_FEATURED };
    });
  }
  return apiFetch("/cafeteria/featured", { method: "PUT", body: JSON.stringify({ itemIds }) });
}

export async function setFeaturedImage(itemId: string, image: Blob | null): Promise<{ items: FeaturedFood[]; max: number }> {
  if (!isLive("cafeteria")) {
    await delay(120);
    const data = image ? await blobToDataUrl(image) : undefined;
    return writeDb((raw) => {
      const db = raw as PromoDb;
      const vendorId = me(db, "cafeteria").vendorId!;
      const row = (db.featured?.[vendorId] ?? []).find((f) => f.itemId === itemId);
      if (!row) throw new ApiError(404, image ? "Feature this food first, then add its photo." : "This food isn't featured.");
      row.image = data;
      return { items: demoFeatured(db, vendorId, false), max: MAX_FEATURED };
    });
  }
  if (!image) return apiFetch(`/cafeteria/featured/${encodeURIComponent(itemId)}/image`, { method: "DELETE" });
  const form = new FormData();
  form.set("image", image, image.type === "image/png" ? "food.png" : image.type === "image/webp" ? "food.webp" : "food.jpg");
  return apiFetch(`/cafeteria/featured/${encodeURIComponent(itemId)}/image`, { method: "PUT", body: form });
}
