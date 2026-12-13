"""Cafeteria promotions: two separate systems (migration 030).

SYSTEM A: Explore Foods ads (an admin approves each one)
GET   /api/cafeteria/ads                    my requests, newest first, and the rules (AdRules)
POST  /api/cafeteria/ads                    multipart {title, description, startAt (ISO with offset), image}
POST  /api/cafeteria/ads/<id>/withdraw      a pending request of mine
GET   /api/admin/ads?status=                every request (pending first), for the approval page
POST  /api/admin/ads/<id>/approve           {startAt?} the display start (default: the one asked for)
POST  /api/admin/ads/<id>/reject            {reason}
GET   /api/ads/live                         approved ads showing right now (public)
GET   /api/media/ads/<id>                   the image: public once approved; otherwise its cafeteria's or an admin's

Rules: asked at least 24 hours before the requested start; one request per cafeteria per campus day
(a database key, so two at once can't both pass); shown only once approved, for 24 hours from the
approved start, then never again; one approved ad per cafeteria at a time (no overlap); pending,
rejected and withdrawn ads never show. Image: 16:9, 1200 x 675 recommended, JPG/PNG/WebP, 5 MB.

SYSTEM B: featured foods on a cafeteria's own page (no approval)
GET   /api/cafeteria/featured               my featured foods (all, with why any is hidden)
PUT   /api/cafeteria/featured               {itemIds: [..at most 3]} replace the list, in order
PUT   /api/cafeteria/featured/<item>/image  multipart {image} own 4:3 photo (optional; 800 x 600)
DELETE /api/cafeteria/featured/<item>/image back to the menu photo
GET   /api/vendors/<id>/featured            what customers see (public): available ones only
GET   /api/media/featured/<file>            a featured-food photo (public)

Only the cafeteria's own food can be featured, only while it can be ordered; an item that becomes
unavailable or sells out is hidden from customers by itself, and comes back when it can be ordered.
"""
from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request, send_file

import diet
import uploads
from auth import current_user, optional_user, require_role
from catalog import DEFAULT_IMAGE, menu_item_json
from common import error, local_now, log_event, new_id, notify, notify_vendor, settings, utcnow
from db import query, query_one, transaction
from serializers import iso

bp = Blueprint("promotions", __name__)

AD_LEAD = timedelta(hours=24)
AD_LENGTH = timedelta(hours=24)
AD_MAX_AHEAD = timedelta(days=60)
MAX_FEATURED = 3
TITLE_LEN = (3, 80)
DESC_LEN = (10, 200)


class PromoError(Exception):
    def __init__(self, status: int, message: str, field: str | None = None):
        super().__init__(message)
        self.status, self.message, self.field = status, message, field


@bp.errorhandler(PromoError)
def _promo_error(exc: PromoError):
    body = {"error": exc.message}
    if exc.field:
        body["field"] = exc.field
    return jsonify(body), exc.status


def _my_vendor() -> str:
    vid = current_user().get("vendor_id")
    if not vid:
        raise PromoError(404, "No cafeteria is linked to this account yet.")
    return vid


def _parse_start(raw) -> datetime:
    """An ISO time with its offset (or Z) -> naive UTC. A time without an offset is campus time."""
    text = str(raw or "").strip()
    if not text:
        raise PromoError(400, "Choose when the ad should start.", "startAt")
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise PromoError(400, "Choose a valid start date and time.", "startAt")
    if at.tzinfo is None:
        at = at.replace(tzinfo=local_now().tzinfo)
    return at.astimezone(timezone.utc).replace(tzinfo=None, second=0, microsecond=0)


def _text(body, key: str, label: str, bounds: tuple[int, int]) -> str:
    value = " ".join(str(body.get(key) or "").split())
    if not bounds[0] <= len(value) <= bounds[1]:
        raise PromoError(400, f"{label} must be {bounds[0]} to {bounds[1]} characters.", key)
    return value


def ad_status(row: dict, now: datetime) -> str:
    """pending, rejected, withdrawn, scheduled (approved, not started), live, or expired."""
    if row["status"] != "approved":
        return row["status"]
    if now < row["approved_start"]:
        return "scheduled"
    return "live" if now < row["approved_end"] else "expired"


def ad_json(row: dict, now: datetime, *, admin: bool = False) -> dict:
    out = {
        "id": row["id"],
        "vendorId": row["vendor_id"],
        "vendorName": row.get("vendor_name"),
        "title": row["title"],
        "description": row["description"],
        "imageUrl": f"/media/ads/{row['id']}",
        "requestedStart": iso(row["requested_start"]),
        "approvedStart": iso(row["approved_start"]),
        "approvedEnd": iso(row["approved_end"]),
        "status": row["status"],
        "displayStatus": ad_status(row, now),
        "rejectReason": row["reject_reason"],
        "createdAt": iso(row["created_at"]),
        "reviewedAt": iso(row["reviewed_at"]),
    }
    if admin:
        out["reviewedBy"] = row.get("reviewer_name")
    return out


def ad_rules(vendor_id: str | None, now: datetime) -> dict:
    today = local_now().date()
    used = bool(vendor_id and query_one("SELECT 1 FROM explore_ads WHERE vendor_id = %s AND request_day = %s",
                                        (vendor_id, today)))
    spec = uploads.PROMO_SPECS["ads"]
    return {"leadHours": int(AD_LEAD.total_seconds() // 3600), "displayHours": int(AD_LENGTH.total_seconds() // 3600),
            "maxAheadDays": AD_MAX_AHEAD.days, "earliestStart": iso(now + AD_LEAD), "canSubmitToday": not used,
            "titleMax": TITLE_LEN[1], "descriptionMax": DESC_LEN[1],
            "image": {"ratio": "16:9", "recommended": list(spec["recommended"]), "minimum": list(spec["minimum"]),
                      "maxMb": 5, "formats": ["JPG", "PNG", "WebP"]}}


# ------------------------------------------------------------------ System A: cafeteria
@bp.get("/cafeteria/ads")
@require_role("cafeteria")
def my_ads():
    vid = _my_vendor()
    now = utcnow()
    rows = query("SELECT * FROM explore_ads WHERE vendor_id = %s ORDER BY created_at DESC, seq DESC", (vid,))
    return jsonify(ads=[ad_json(r, now) for r in rows], rules=ad_rules(vid, now))


@bp.post("/cafeteria/ads")
@require_role("cafeteria")
def request_ad():
    vid = _my_vendor()
    user = current_user()
    form = request.form
    title = _text(form, "title", "The title", TITLE_LEN)
    description = _text(form, "description", "The description", DESC_LEN)
    start = _parse_start(form.get("startAt"))
    now = utcnow()
    if start < now + AD_LEAD:
        raise PromoError(400, "Ads must be requested at least 24 hours before they start. Choose a later start.",
                         "startAt")
    if start > now + AD_MAX_AHEAD:
        raise PromoError(400, f"Choose a start within the next {AD_MAX_AHEAD.days} days.", "startAt")
    try:
        image = uploads.read_promo_image(request.files.get("image"), "ads")
    except uploads.UploadError as exc:
        raise PromoError(400, str(exc), "image")
    if not image:
        raise PromoError(400, "Add the ad's image (16:9, 1200 x 675 recommended).", "image")
    saved = uploads.save_promo_image("ads", *image)
    today = local_now().date()
    import pymysql
    try:
        with transaction() as tx:
            vendor = tx.query_one("SELECT id, name, archived_at FROM vendors WHERE id = %s FOR UPDATE", (vid,))
            if not vendor or vendor["archived_at"]:
                raise PromoError(404, "This cafeteria isn't active on J Eats.")
            if tx.query_one("SELECT 1 FROM explore_ads WHERE vendor_id = %s AND request_day = %s", (vid, today)):
                raise PromoError(409, "You've already sent an ad request today. You can send another tomorrow.")
            aid = new_id("ad")
            tx.execute(
                """INSERT INTO explore_ads (id, vendor_id, title, description, image_path, requested_start, request_day,
                                            status, created_by, created_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending', %s, %s)""",
                (aid, vid, title, description, saved, start, today, user["id"], now),
            )
            notify(tx, role="admin", title="Explore ad to review", href="/admin/ads", type="ad_request",
                   body=f"{vendor['name']} asked to show “{title}” in Explore Foods.")
            log_event(tx, "info", f"{vendor['name']} requested Explore ad {aid}")
            row = tx.query_one("SELECT * FROM explore_ads WHERE id = %s", (aid,))
    except pymysql.err.IntegrityError:
        uploads.remove_promo_image(saved)  # the one-a-day key: another request won the race
        raise PromoError(409, "You've already sent an ad request today. You can send another tomorrow.")
    except PromoError:
        uploads.remove_promo_image(saved)
        raise
    return jsonify(ad_json(row, now)), 201


@bp.post("/cafeteria/ads/<ad_id>/withdraw")
@require_role("cafeteria")
def withdraw_ad(ad_id: str):
    vid = _my_vendor()
    now = utcnow()
    with transaction() as tx:
        row = tx.query_one("SELECT * FROM explore_ads WHERE id = %s AND vendor_id = %s FOR UPDATE", (ad_id, vid))
        if not row:
            raise PromoError(404, "Ad request not found.")
        if row["status"] != "pending":
            raise PromoError(409, "Only a request still waiting for review can be withdrawn.")
        tx.execute("UPDATE explore_ads SET status = 'withdrawn' WHERE id = %s", (ad_id,))
        row = tx.query_one("SELECT * FROM explore_ads WHERE id = %s", (ad_id,))
    return jsonify(ad_json(row, now))


# ------------------------------------------------------------------ System A: admin
ADMIN_SQL = """SELECT a.*, v.name AS vendor_name, r.name AS reviewer_name FROM explore_ads a
               JOIN vendors v ON v.id = a.vendor_id LEFT JOIN users r ON r.id = a.reviewed_by"""


@bp.get("/admin/ads")
@require_role("admin")
def admin_ads():
    now = utcnow()
    status = request.args.get("status") or ""
    where, params = "", ()
    if status in ("pending", "approved", "rejected", "withdrawn"):
        where, params = " WHERE a.status = %s", (status,)
    rows = query(ADMIN_SQL + where + " ORDER BY (a.status = 'pending') DESC, a.requested_start, a.seq LIMIT 200", params)
    return jsonify([ad_json(r, now, admin=True) for r in rows])


@bp.post("/admin/ads/<ad_id>/approve")
@require_role("admin")
def approve_ad(ad_id: str):
    admin = current_user()
    body = request.get_json(silent=True) or {}
    now = utcnow()
    with transaction() as tx:
        peek = tx.query_one("SELECT vendor_id FROM explore_ads WHERE id = %s", (ad_id,))
        if not peek:
            raise PromoError(404, "Ad request not found.")
        # The cafeteria's row first: two approvals for one cafeteria wait for each other (no overlap).
        tx.query_one("SELECT id FROM vendors WHERE id = %s FOR UPDATE", (peek["vendor_id"],))
        row = tx.query_one("SELECT * FROM explore_ads WHERE id = %s FOR UPDATE", (ad_id,))
        if row["status"] != "pending":
            raise PromoError(409, f"This request is already {row['status']}.")
        start = _parse_start(body["startAt"]) if body.get("startAt") else row["requested_start"]
        if start < now - timedelta(minutes=5):
            raise PromoError(400, "The start time has passed. Choose a new start time to approve it.", "startAt")
        end = start + AD_LENGTH
        clash = tx.query_one(
            """SELECT title, approved_start FROM explore_ads WHERE vendor_id = %s AND status = 'approved' AND id <> %s
               AND approved_start < %s AND approved_end > %s""",
            (row["vendor_id"], ad_id, end, start))
        if clash:
            raise PromoError(409, f"This cafeteria already has an approved ad (“{clash['title']}”) in that time. "
                                  "Choose another start time.", "startAt")
        tx.execute("""UPDATE explore_ads SET status = 'approved', approved_start = %s, approved_end = %s,
                             reviewed_by = %s, reviewed_at = %s, reject_reason = NULL WHERE id = %s""",
                   (start, end, admin["id"], now, ad_id))
        when = start.replace(tzinfo=timezone.utc).astimezone(local_now().tzinfo).strftime("%d %b, %I:%M %p")
        notify_vendor(tx, row["vendor_id"], "Explore ad approved",
                      f"“{row['title']}” shows in Explore Foods for 24 hours from {when}.", "/cafeteria/promotions",
                      type="ad_approved")
        log_event(tx, "info", f"Admin {admin['name']} approved Explore ad {ad_id}")
        out = tx.query_one(ADMIN_SQL + " WHERE a.id = %s", (ad_id,))
    return jsonify(ad_json(out, now, admin=True))


@bp.post("/admin/ads/<ad_id>/reject")
@require_role("admin")
def reject_ad(ad_id: str):
    admin = current_user()
    reason = " ".join(str((request.get_json(silent=True) or {}).get("reason") or "").split())
    if not 3 <= len(reason) <= 255:
        raise PromoError(400, "Give the cafeteria a reason (3 to 255 characters).", "reason")
    now = utcnow()
    with transaction() as tx:
        row = tx.query_one("SELECT * FROM explore_ads WHERE id = %s FOR UPDATE", (ad_id,))
        if not row:
            raise PromoError(404, "Ad request not found.")
        if row["status"] != "pending":
            raise PromoError(409, f"This request is already {row['status']}.")
        tx.execute("""UPDATE explore_ads SET status = 'rejected', reject_reason = %s, reviewed_by = %s, reviewed_at = %s
                      WHERE id = %s""", (reason, admin["id"], now, ad_id))
        notify_vendor(tx, row["vendor_id"], "Explore ad not approved", f"“{row['title']}”: {reason}",
                      "/cafeteria/promotions", type="ad_rejected")
        log_event(tx, "info", f"Admin {admin['name']} rejected Explore ad {ad_id}")
        out = tx.query_one(ADMIN_SQL + " WHERE a.id = %s", (ad_id,))
    return jsonify(ad_json(out, now, admin=True))


# ------------------------------------------------------------------ System A: customers
@bp.get("/ads/live")
def live_ads():
    """Approved ads inside their 24 hours, and when that list next changes (so screens refresh then)."""
    now = utcnow()
    rows = query(
        """SELECT a.*, v.name AS vendor_name FROM explore_ads a JOIN vendors v ON v.id = a.vendor_id
           WHERE a.status = 'approved' AND a.approved_start <= %s AND a.approved_end > %s AND v.archived_at IS NULL
           ORDER BY a.approved_start, a.seq LIMIT 12""",
        (now, now),
    )
    nxt = query_one(
        """SELECT MIN(t) AS t FROM (
             SELECT approved_end AS t FROM explore_ads WHERE status = 'approved' AND approved_end > %s
             UNION ALL SELECT approved_start FROM explore_ads WHERE status = 'approved' AND approved_start > %s) x""",
        (now, now))
    ads = [{k: v for k, v in ad_json(r, now).items()
            if k in ("id", "vendorId", "vendorName", "title", "description", "imageUrl", "approvedStart", "approvedEnd")}
           for r in rows]
    return jsonify(ads=ads, nextChangeAt=iso(nxt["t"]) if nxt and nxt["t"] else None, serverTime=iso(now))


@bp.get("/media/ads/<ad_id>")
def ad_image(ad_id: str):
    row = query_one("SELECT vendor_id, status, approved_start, approved_end, image_path FROM explore_ads WHERE id = %s",
                    (ad_id,))
    if not row:
        return error(404, "Image not found.")
    public = row["status"] == "approved"
    if not public:
        viewer = optional_user()
        if not viewer or not (viewer["role"] == "admin" or (viewer["role"] == "cafeteria"
                                                           and viewer.get("vendor_id") == row["vendor_id"])):
            return error(404, "Image not found.")
    return _send(row["image_path"], public)


def _send(rel: str, public: bool):
    try:
        path = uploads.promo_image_path(rel)
    except uploads.UploadError:
        return error(404, "Image not found.")
    if not path.is_file():
        return error(404, "Image not found.")
    ext = rel.rsplit(".", 1)[-1]
    resp = send_file(path, mimetype=uploads.ALLOWED[ext][0], max_age=3600 if public else 0)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "public, max-age=3600" if public else "private, no-store"
    return resp


# ------------------------------------------------------------------ System B: featured foods
def _orderable(item: dict, vendor: dict | None) -> tuple[bool, str | None]:
    if not vendor or vendor.get("archived_at"):
        return False, "cafeteria_retired"
    if not item["available"]:
        return False, "unavailable"
    if item.get("auto_hidden") or item["stock"] <= 0:
        return False, "sold_out"
    return True, None


def _featured(vendor_id: str, *, public: bool) -> list[dict]:
    vendor = query_one("SELECT * FROM vendors WHERE id = %s", (vendor_id,))
    rows = query("""SELECT f.position, f.image_path AS featured_image, m.* FROM vendor_featured_items f
                    JOIN menu_items m ON m.id = f.item_id AND m.vendor_id = f.vendor_id
                    WHERE f.vendor_id = %s ORDER BY f.position""", (vendor_id,))
    fee = settings()["delivery_fee"]
    rows = diet.attach(query, rows)
    out = []
    for r in rows:
        ok, why = _orderable(r, vendor)
        if public and not ok:
            continue  # hidden automatically while it can't be ordered
        item = menu_item_json(r, fee)
        out.append({"position": int(r["position"]), "itemId": r["id"], "item": item,
                    "imageUrl": f"/media/{r['featured_image']}" if r["featured_image"] else (r["image_url"] or DEFAULT_IMAGE),
                    "customImage": bool(r["featured_image"]), "visible": ok, "hiddenReason": why})
    return out


@bp.get("/vendors/<vendor_id>/featured")
def vendor_featured(vendor_id: str):
    return jsonify(_featured(vendor_id, public=True))


@bp.get("/cafeteria/featured")
@require_role("cafeteria")
def my_featured():
    spec = uploads.PROMO_SPECS["featured"]
    return jsonify(items=_featured(_my_vendor(), public=False), max=MAX_FEATURED,
                   image={"ratio": "4:3", "recommended": list(spec["recommended"]), "minimum": list(spec["minimum"]),
                          "maxMb": 5, "formats": ["JPG", "PNG", "WebP"]})


@bp.put("/cafeteria/featured")
@require_role("cafeteria")
def set_featured():
    vid = _my_vendor()
    ids = (request.get_json(silent=True) or {}).get("itemIds")
    if not isinstance(ids, list) or not all(isinstance(i, str) and i for i in ids):
        raise PromoError(400, "Send the list of item ids to feature.")
    if len(ids) > MAX_FEATURED:
        raise PromoError(400, f"Feature at most {MAX_FEATURED} foods.")
    if len(set(ids)) != len(ids):
        raise PromoError(400, "Each food can be featured once.")
    with transaction() as tx:
        # Lock the cafeteria row so two saves at once can't mix their lists.
        vendor = tx.query_one("SELECT * FROM vendors WHERE id = %s FOR UPDATE", (vid,))
        items = {}
        if ids:
            marks = ", ".join(["%s"] * len(ids))
            items = {m["id"]: m for m in tx.query(f"SELECT * FROM menu_items WHERE id IN ({marks})", tuple(ids))}
        for i in ids:
            item = items.get(i)
            if not item or item["vendor_id"] != vid:
                raise PromoError(404, "Only foods from your own menu can be featured.")
            ok, why = _orderable(item, vendor)
            if not ok:
                raise PromoError(409, f"{item['name']} can't be featured while it is "
                                      f"{'sold out' if why == 'sold_out' else 'unavailable'}.")
        kept = {r["item_id"]: r["image_path"] for r in tx.query(
            "SELECT item_id, image_path FROM vendor_featured_items WHERE vendor_id = %s", (vid,))}
        tx.execute("DELETE FROM vendor_featured_items WHERE vendor_id = %s", (vid,))
        now = utcnow()
        for pos, i in enumerate(ids, start=1):
            tx.execute("""INSERT INTO vendor_featured_items (vendor_id, position, item_id, image_path, created_at)
                          VALUES (%s, %s, %s, %s, %s)""", (vid, pos, i, kept.get(i), now))
        dropped = [p for i, p in kept.items() if i not in ids and p]
        log_event(tx, "info", f"{vendor['name']} featured {len(ids)} food(s)")
    for p in dropped:
        uploads.remove_promo_image(p)
    return jsonify(items=_featured(vid, public=False), max=MAX_FEATURED)


@bp.put("/cafeteria/featured/<item_id>/image")
@require_role("cafeteria")
def set_featured_image(item_id: str):
    vid = _my_vendor()
    try:
        image = uploads.read_promo_image(request.files.get("image"), "featured")
    except uploads.UploadError as exc:
        raise PromoError(400, str(exc), "image")
    if not image:
        raise PromoError(400, "Choose a 4:3 photo (800 x 600 recommended).", "image")
    saved = uploads.save_promo_image("featured", *image)
    old = None
    try:
        with transaction() as tx:
            row = tx.query_one("SELECT * FROM vendor_featured_items WHERE vendor_id = %s AND item_id = %s FOR UPDATE",
                               (vid, item_id))
            if not row:
                raise PromoError(404, "Feature this food first, then add its photo.")
            old = row["image_path"]
            tx.execute("UPDATE vendor_featured_items SET image_path = %s WHERE vendor_id = %s AND item_id = %s",
                       (saved, vid, item_id))
    except PromoError:
        uploads.remove_promo_image(saved)
        raise
    uploads.remove_promo_image(old)
    return jsonify(items=_featured(vid, public=False), max=MAX_FEATURED)


@bp.delete("/cafeteria/featured/<item_id>/image")
@require_role("cafeteria")
def clear_featured_image(item_id: str):
    vid = _my_vendor()
    with transaction() as tx:
        row = tx.query_one("SELECT * FROM vendor_featured_items WHERE vendor_id = %s AND item_id = %s FOR UPDATE",
                           (vid, item_id))
        if not row:
            raise PromoError(404, "This food isn't featured.")
        tx.execute("UPDATE vendor_featured_items SET image_path = NULL WHERE vendor_id = %s AND item_id = %s",
                   (vid, item_id))
    uploads.remove_promo_image(row["image_path"])
    return jsonify(items=_featured(vid, public=False), max=MAX_FEATURED)


@bp.get("/media/featured/<name>")
def featured_image(name: str):
    return _send(f"featured/{name}", True)
