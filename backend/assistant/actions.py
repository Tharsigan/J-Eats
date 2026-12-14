"""Joe 2.0 confirmed actions: Joe prepares, the user confirms, J-Eats does it.

    prepare (a tool Gemini or the router calls)   validate + quote, store ai_actions 'proposed'
    update  (PATCH /api/ai/actions/<id>)           the card's edits, re-quoted in Python (no Gemini)
    confirm (POST  /api/ai/actions/<id>/confirm)   the user's click: proposed -> running (once),
                                                   call the EXISTING route as the user (bridge.py),
                                                   verify the result in MariaDB, record it
    cancel  (POST  /api/ai/actions/<id>/cancel)

Rules that keep it honest:

* There is no confirm tool: Gemini can prepare, never execute.
* The quote here is a preview. The route decides: POST /api/orders re-checks every price, stock
  level, slot, fee, wallet balance and rule inside its own transaction, and its refusal is shown to
  the user in its own words. Nothing here places an order, moves stock or money by itself.
* Success is only reported after the result is read back from the database with the owner rule
  (an order: customer_id = me and created after this action was confirmed).
* proposed -> running is one conditional UPDATE, so a double click or a second tab runs it once.
* Every step is logged in system_logs (log_event) and kept on the row (the audit trail).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import campus_geo
import catalog
import dropoffs
import order_rules
from common import local_now, log_event, money, new_id, rs, settings, utcnow
from db import query, query_one, transaction
from order_flow import ACTIVE
from wallet_views import wallet_json

from . import bridge, conversations
from . import settings as joe_settings
from .errors import AssistantError, AssistantNotFound

KINDS = ("place_order", "add_to_cart", "complaint", "job_action", "order_step")
SPICES = ("mild", "medium", "hot")
PAYMENTS = ("wallet", "cash", "card")
COMPLAINT_CATEGORIES = ("missing_item", "wrong_item", "food_quality", "late_delivery", "rider_conduct",
                        "refund_issue", "payment_issue", "other")
COMPLAINT_LABELS = {"missing_item": "Missing item", "wrong_item": "Wrong item", "food_quality": "Food quality",
                    "late_delivery": "Late delivery", "rider_conduct": "Rider conduct",
                    "refund_issue": "Refund problem", "payment_issue": "Payment problem", "other": "Other"}
JOB_ACTIONS = ("accept", "decline", "release", "pickup")
MAX_QTY = 20
TITLES = {"place_order": "Place this order", "add_to_cart": "Add to your cart", "complaint": "Report a problem",
          "job_action": "Rider job", "order_step": "Kitchen step"}


class ActionError(AssistantError):
    """The request can't be prepared (bad item, not yours, wrong role): shown to Gemini or the user."""


# ---------------------------------------------------------------- storage
def _row(user: dict, action_id: str) -> dict:
    row = query_one("SELECT * FROM ai_actions WHERE id = %s AND user_id = %s", (str(action_id)[:40], user["id"]))
    if not row:
        raise AssistantNotFound("That action was not found.")
    if row["status"] == "proposed" and row["expires_at"] <= utcnow():
        with transaction() as tx:
            tx.execute("UPDATE ai_actions SET status = 'expired', updated_at = %s WHERE id = %s AND status = 'proposed'",
                       (utcnow(), row["id"]))
        row["status"] = "expired"
    return row


def _load(row: dict, col: str) -> dict:
    try:
        return json.loads(row.get(col) or "{}") or {}
    except ValueError:
        return {}


def _store(user: dict, conversation_id: str | None, kind: str, payload: dict, quote: dict) -> dict:
    aid = new_id("act")
    now = utcnow()
    ttl = int(joe_settings.get("AI_ACTION_TTL_MINUTES"))
    with transaction() as tx:
        tx.execute("""INSERT INTO ai_actions (id, user_id, conversation_id, kind, status, payload_json, quote_json,
                                              created_at, updated_at, expires_at)
                      VALUES (%s, %s, %s, %s, 'proposed', %s, %s, %s, %s, %s)""",
                   (aid, user["id"], conversation_id, kind, json.dumps(payload), json.dumps(quote, default=str),
                    now, now, now + timedelta(minutes=ttl)))
        log_event(tx, "info", f"Joe prepared {kind} {aid} for {user['id']}")
    return query_one("SELECT * FROM ai_actions WHERE id = %s", (aid,))


# ---------------------------------------------------------------- order lines
def _clean_lines(raw) -> list[dict]:
    if not isinstance(raw, list) or not raw:
        raise ActionError("Say which food and how many.")
    out: dict[tuple[str, str], int] = {}
    for line in raw[:10]:
        if not isinstance(line, dict):
            continue
        item = str(line.get("item_id") or line.get("itemId") or "").strip()[:40]
        try:
            qty = int(line.get("quantity", 1))
        except (TypeError, ValueError):
            raise ActionError("Quantities must be whole numbers.") from None
        if not item:
            continue
        if qty < 1 or qty > MAX_QTY:
            raise ActionError(f"Quantities must be between 1 and {MAX_QTY}.")
        spice = line.get("spice") if line.get("spice") in SPICES else "medium"
        out[(item, spice)] = out.get((item, spice), 0) + qty
    if not out:
        raise ActionError("Say which food and how many.")
    return [{"itemId": i, "quantity": min(q, MAX_QTY), "spice": s} for (i, s), q in out.items()]


def _items(lines: list[dict]) -> dict[str, dict]:
    ids = sorted({l["itemId"] for l in lines})
    rows = catalog.find_items(query, item_ids=ids, available_only=False, limit=20)
    found = {r["id"]: r for r in rows}
    missing = [i for i in ids if i not in found]
    if missing:
        raise ActionError("I couldn't find that food on the menu. Search the menu first and use the item it returns.")
    return found


def _priced_lines(lines: list[dict], items: dict[str, dict]) -> tuple[list[dict], list[str], float]:
    out, problems, subtotal = [], [], 0.0
    for l in lines:
        r = items[l["itemId"]]
        orderable = bool(r["available"]) and not r.get("auto_hidden") and r["stock"] > 0
        line_total = float(r["price"]) * l["quantity"]
        subtotal += line_total
        out.append({"itemId": r["id"], "name": r["name"], "vendorId": r["vendor_id"], "vendorName": r.get("vendor_name"),
                    "image": r.get("image_url") or catalog.DEFAULT_IMAGE, "unitPrice": money(r["price"]),
                    "quantity": l["quantity"], "spice": l["spice"], "lineTotal": money(line_total),
                    "stock": max(0, int(r["stock"]))})
        if not orderable:
            problems.append(f"{r['name']} is sold out.")
        elif r["stock"] < l["quantity"]:
            problems.append(f"Only {r['stock']} × {r['name']} left. Lower the quantity.")
    return out, problems, subtotal


# ---------------------------------------------------------------- place_order: quote
def _dropoff_points() -> list[dict]:
    try:
        rows = query("SELECT id, name FROM campus_locations WHERE active = TRUE AND is_dropoff = TRUE "
                     "ORDER BY sort_order, name LIMIT 40")
    except Exception:  # noqa: BLE001 - migration 021 not applied: no verified drop-off points
        return []
    return [{"id": r["id"], "name": r["name"]} for r in rows]


def _buildings() -> list[dict]:
    """Campus buildings a customer can pick, from J-Eats' own campus map (the list checkout's search uses),
    plus any verified drop-off points. Ids: "place:<id>" or "drop:<id>"."""
    out, seen = [], set()
    for d in _dropoff_points():
        out.append({"id": f"drop:{d['id']}", "name": d["name"], "kind": "Drop-off point"})
        seen.add(d["name"].lower())
    places = []
    for f in campus_geo.campus().places:
        props = f.get("properties") or {}
        if props.get("category") == "area" or not campus_geo.map_point(f):
            continue
        if props.get("name", "").lower() in seen:
            continue
        places.append({"id": f"place:{props['id']}", "name": props["name"],
                       "kind": {"canteen": "Canteen", "hostel": "Hostel"}.get(props.get("category"), "Building")})
    return out + sorted(places, key=lambda x: x["name"].lower())


def _building_point(building_id: str):
    """(name, lat, lng) of a campus place by its "place:<id>" id, from the server's own map; None if unknown."""
    if not building_id.startswith("place:"):
        return None
    pid = building_id.split(":", 1)[1]
    for f in campus_geo.campus().places:
        props = f.get("properties") or {}
        if props.get("id") == pid and props.get("category") != "area":
            pt = campus_geo.map_point(f)
            return (props["name"], pt[0], pt[1]) if pt else None
    return None


def _match_building(text: str) -> str | None:
    """A building id when the typed destination names exactly one campus building (e.g. "Library")."""
    t = " ".join(text.lower().split())
    if len(t) < 3:
        return None
    exact = [b for b in _buildings() if b["name"].lower() == t]
    if exact:
        return exact[0]["id"]
    near = [b for b in _buildings() if t in b["name"].lower()]
    return near[0]["id"] if len(near) == 1 else None


def _order_payload(a: dict, base: dict | None = None) -> dict:
    p = dict(base or {})
    if "items" in a or "lines" in a:
        p["lines"] = _clean_lines(a.get("items") if "items" in a else a.get("lines"))
    for key, src in (("fulfillment", "fulfillment"), ("slot", "slot"), ("payment", "payment"),
                     ("addressId", "address_id"), ("dropLocationId", "drop_location_id"),
                     ("destination", "destination"), ("scheduledFor", "date"), ("notes", "notes")):
        for k in (src, key):
            if k in a:
                v = a[k]
                p[key] = str(v).strip()[:160] if v not in (None, "") else None
    if "pre_order" in a or "preOrder" in a:
        p["preOrder"] = bool(a.get("pre_order", a.get("preOrder")))
    # Where to deliver (Joe's card): a campus building, or the customer's current location.
    for k in ("building", "building_id"):
        if a.get(k):
            p["building"] = str(a[k]).strip()[:80]
            p.update(currentLocation=None, addressId=None, dropLocationId=None, destination=None)
    cur = a.get("currentLocation", a.get("current_location"))
    if isinstance(cur, dict):
        try:
            p["currentLocation"] = {"lat": round(float(cur["lat"]), 6), "lng": round(float(cur["lng"]), 6)}
        except (KeyError, TypeError, ValueError):
            raise ActionError("That location couldn't be read. Try again or choose a building.") from None
        p.update(building=None, addressId=None, dropLocationId=None, destination=None)
    if p.get("destination") and not p.get("building") and not p.get("currentLocation"):
        hit = _match_building(p["destination"])
        if hit:
            p.update(building=hit, destination=None)
    if p.get("fulfillment") not in (None, "pickup", "delivery"):
        raise ActionError("Fulfilment must be pickup or delivery.")
    if p.get("payment") not in (None, *PAYMENTS):
        raise ActionError("Payment must be wallet, cash or card.")
    if p.get("fulfillment") == "pickup":
        p.update(addressId=None, dropLocationId=None, destination=None)
    if p.get("addressId"):
        p.update(dropLocationId=None, destination=None, building=None, currentLocation=None)
    if p.get("dropLocationId"):
        p.update(addressId=None, building=None, currentLocation=None)
    if p.get("fulfillment") == "pickup":
        p.update(building=None, currentLocation=None)
    if p.get("scheduledFor"):
        try:
            day = datetime.strptime(p["scheduledFor"][:10], "%Y-%m-%d").date()
        except ValueError:
            raise ActionError("Dates look like 2026-12-15.") from None
        p["scheduledFor"] = day.isoformat()
        if day > local_now().date():
            p["preOrder"] = True
    if not p.get("lines"):
        raise ActionError("Say which food and how many.")
    return p


def quote_order(user: dict, p: dict) -> dict:
    items = _items(p["lines"])
    lines, problems, subtotal = _priced_lines(p["lines"], items)
    vendor_ids = list(dict.fromkeys(l["vendorId"] for l in lines))
    vendors = {v["id"]: v for v in query("SELECT * FROM vendors")}
    missing: list[str] = []
    cfg = settings()
    now = local_now()
    day = datetime.strptime(p["scheduledFor"], "%Y-%m-%d").date() if p.get("scheduledFor") else now.date()
    pre_order = bool(p.get("preOrder"))
    for_today = not pre_order or day <= now.date()

    if not cfg["ordering_open"]:
        problems.append("Ordering is paused by the campus administrator right now.")
    active = query(f"SELECT vendor_id, pre_order, scheduled_for FROM orders WHERE customer_id = %s "
                   f"AND status IN ({', '.join(['%s'] * len(ACTIVE))})", (user["id"], *ACTIVE))
    rule = order_rules.check_cart([l["vendorId"] for l in lines], vendors, active, now.date(), for_today)
    if rule:
        problems.append(rule[1])
    for vid in vendor_ids:
        v = vendors.get(vid)
        if v and not v["open_now"]:
            problems.append(f"{v['name']} is closed right now.")
        elif v and for_today and catalog.closed_for_today(v, now):
            problems.append(f"{v['name']} has closed for today. Choose a pre-order for another day.")

    # Slots: the same list checkout shows (GET /api/slots for that day).
    slots_res = bridge.call("GET", "/api/slots", query={"date": day.isoformat()})
    slots = [{"id": s["id"], "label": s["label"], "available": s["available"], "hint": s["hint"]}
             for s in (slots_res.data if slots_res.ok and isinstance(slots_res.data, list) else [])]
    if not p.get("fulfillment"):
        missing.append("fulfillment")
    if not p.get("slot"):
        missing.append("slot")
    elif p["slot"] not in {s["id"] for s in slots}:
        problems.append("Choose one of the listed time slots.")
    else:
        direct = p.get("payment") == "cash" and p.get("fulfillment") == "delivery"
        lead = catalog.slot_lead_minutes(pre_order, direct)
        if catalog.slot_too_soon(p["slot"], day, now, lead=lead):
            problems.append(f"That slot is too soon: order at least {lead} minutes before it. Choose a later slot.")
        for vid in vendor_ids:
            v = vendors.get(vid)
            if v and catalog.slot_outside_hours(v, p["slot"]):
                problems.append(f"{v['name']} is not open at {p['slot']}.")
    if not p.get("payment"):
        missing.append("payment")

    # Fee: the same figure checkout shows (GET /api/admin/settings -> myRiderFee).
    fee = 0.0
    st = bridge.call("GET", "/api/admin/settings")
    s = st.data if st.ok and isinstance(st.data, dict) else {}
    gateway = s.get("paymentGateway", "unavailable")
    if p.get("fulfillment") == "delivery":
        fee = float(s.get("myRiderFee") or 0)
        if not (p.get("addressId") or p.get("dropLocationId") or p.get("destination") or p.get("building")
                or p.get("currentLocation")):
            missing.append("destination")
    if p.get("payment") == "card" and gateway not in ("payhere", "simulated"):
        problems.append("Card payments aren't available yet. Pay with your wallet or cash.")
    if p.get("payment") == "cash" and p.get("fulfillment") != "delivery" and not pre_order \
            and now.hour >= int(cfg["cash_cutoff_hour"]):
        problems.append(f"Cash orders close at {cfg['cash_cutoff_hour']}:00 for same-day orders. "
                        "Pay from your wallet, or pre-order for another day.")
    wallet = wallet_json(user["id"])
    if p.get("payment") == "wallet" and float(wallet["balance"]) < subtotal:
        problems.append(f"Your wallet balance {rs(wallet['balance'])} is lower than {rs(subtotal)}. Top up first.")

    addresses = []
    ar = bridge.call("GET", "/api/me/addresses")
    if ar.ok and isinstance(ar.data, list):
        addresses = [{"id": x["id"], "label": x.get("label"), "destination": x.get("destination")} for x in ar.data]
    dest_label, resolved = None, None
    if p.get("addressId"):
        dest_label = next((f"{x['label']} · {x['destination']}" for x in addresses if x["id"] == p["addressId"]), None)
        if not dest_label:
            problems.append("That saved address was not found.")
    elif p.get("dropLocationId"):
        dest_label = next((x["name"] for x in _dropoff_points() if x["id"] == p["dropLocationId"]), None)
        if not dest_label:
            problems.append("That drop-off point isn't available. Choose another.")
    elif p.get("building") or p.get("currentLocation"):
        # The same checks as checkout's location picker (dropoffs.py): on campus, not restricted, reachable.
        try:
            if (p.get("building") or "").startswith("drop:"):
                spot = dropoffs.point(p["building"].split(":", 1)[1])
                drop_pin = None
            elif p.get("building"):
                bp = _building_point(p["building"])
                if not bp:
                    raise dropoffs.DropoffError("unknown_place", "That building isn't on the campus map. Choose another.")
                spot = dropoffs.pin(bp[1], bp[2], place=True)
                spot["name"] = bp[0] if spot["kind"] == "pin" else spot["name"]
                drop_pin = {"lat": bp[1], "lng": bp[2], "place": True}
            else:
                cur = p["currentLocation"]
                spot = dropoffs.pin(cur["lat"], cur["lng"])
                drop_pin = {"lat": cur["lat"], "lng": cur["lng"]}
            dest_label = spot["name"]
            resolved = {"name": spot["name"], "dropPin": drop_pin,
                        "dropLocationId": spot["locationId"] if (p.get("building") or "").startswith("drop:") else None}
        except dropoffs.DropoffError as exc:
            problems.append(str(exc))
    elif p.get("destination"):
        dest_label = p["destination"]

    vendor = vendors.get(vendor_ids[0]) if vendor_ids else None
    return {
        "lines": lines, "vendorName": vendor["name"] if vendor else None, "subtotal": money(subtotal),
        "riderFee": money(fee), "payNow": money(subtotal), "currency": "LKR",
        "fulfillment": p.get("fulfillment"), "slot": p.get("slot"),
        "slotLabel": next((s["label"] for s in slots if s["id"] == p.get("slot")), None),
        "date": day.isoformat(), "preOrder": pre_order, "payment": p.get("payment"),
        "destination": dest_label, "addressId": p.get("addressId"), "dropLocationId": p.get("dropLocationId"),
        "building": p.get("building"), "usesCurrentLocation": bool(p.get("currentLocation")), "drop": resolved,
        "walletBalance": money(wallet["balance"]),
        "options": {"slots": slots, "payments": ["wallet", "cash"] + (["card"] if gateway in ("payhere", "simulated") else []),
                    "addresses": addresses, "dropoffs": _dropoff_points() if p.get("fulfillment") == "delivery" else [],
                    "buildings": _buildings() if p.get("fulfillment") == "delivery" else []},
        "missing": missing, "problems": list(dict.fromkeys(problems)),
        "ready": not missing and not problems,
        "notes": ["Prices, stock and the fee are checked again when you confirm."]
                 + (["The rider fee is paid to the rider in cash at the door."] if fee else []),
    }


# ---------------------------------------------------------------- other quotes
def _my_order(user: dict, order_id: str) -> dict:
    row = query_one("SELECT * FROM orders WHERE id = %s AND customer_id = %s", (str(order_id).strip().upper()[:20], user["id"]))
    if not row:
        raise ActionError("No order with that id was found in your orders.")
    return row


def quote_complaint(user: dict, p: dict) -> dict:
    row = _my_order(user, p["orderId"])
    lines = query("SELECT l.qty, m.name FROM order_lines l JOIN menu_items m ON m.id = l.item_id WHERE l.order_id = %s",
                  (row["id"],))
    vendor = query_one("SELECT name FROM vendors WHERE id = %s", (row["vendor_id"],))
    open_one = query_one("SELECT id FROM complaints WHERE order_id = %s AND customer_id = %s "
                         "AND status IN ('open', 'investigating') LIMIT 1", (row["id"], user["id"]))
    problems = ["You already have an open report for this order. Add to it from My Orders."] if open_one else []
    missing = [] if len(p.get("description") or "") >= 10 else ["description"]
    return {"orderId": row["id"], "orderStatus": row["status"], "vendorName": vendor["name"] if vendor else None,
            "items": ", ".join(f"{l['qty']}× {l['name']}" for l in lines)[:160], "category": p["category"],
            "categoryLabel": COMPLAINT_LABELS[p["category"]], "description": p.get("description") or "",
            "categories": [{"id": c, "label": COMPLAINT_LABELS[c]} for c in COMPLAINT_CATEGORIES],
            "missing": missing, "problems": problems, "ready": not missing and not problems,
            "notes": ["A J-Eats admin reads every report and answers in My Orders.",
                      "You can add photos (evidence) from My Orders after sending."]}


def quote_job(user: dict, p: dict) -> dict:
    res = bridge.call("GET", "/api/courier/jobs")
    jobs = res.data if res.ok and isinstance(res.data, list) else []
    job = next((j for j in jobs if j.get("id") == p["jobId"]), None)
    if not job:
        raise ActionError("That job isn't on your board. Ask for available jobs first.")
    problems = []
    status, mine = job.get("status"), job.get("courierId") == user["id"]
    if p["action"] in ("accept", "decline") and status != "open":
        problems.append("That job is no longer open.")
    if p["action"] == "release" and not (mine and status == "accepted"):
        problems.append("You can only hand back a job you accepted and haven't picked up.")
    if p["action"] == "pickup" and not (mine and status == "accepted"):
        problems.append("You can only pick up a job you accepted.")
    labels = {"accept": "Accept this job", "decline": "Decline this job", "release": "Hand this job back",
              "pickup": "Mark as picked up"}
    return {"jobId": job["id"], "orderId": job.get("orderId"), "action": p["action"], "actionLabel": labels[p["action"]],
            "from": job.get("from"), "to": job.get("to"), "distanceM": job.get("distanceM"),
            "cashFee": job.get("cashFee"), "items": job.get("items"), "status": status,
            "pickupToken": p.get("pickupToken"), "missing": [], "problems": problems, "ready": not problems,
            "notes": ["Complete the delivery on Active Delivery with the customer's handover code."]
            if p["action"] == "pickup" else []}


STEP_LABELS = {"accepted": "Accept the order", "preparing": "Start preparing", "ready": "Mark ready",
               "delivered": "Hand over (collected)"}


def quote_step(user: dict, p: dict) -> dict:
    from order_flow import next_steps
    vid = user.get("vendor_id")
    row = query_one("SELECT * FROM orders WHERE id = %s AND vendor_id = %s", (str(p["orderId"]).upper()[:20], vid)) if vid else None
    if not row:
        raise ActionError("No order with that id was found at your cafeteria.")
    steps = [s for s in next_steps(row, "cafeteria") if s != "cancelled"]
    target = steps[0] if steps else None
    lines = query("SELECT l.qty, m.name FROM order_lines l JOIN menu_items m ON m.id = l.item_id WHERE l.order_id = %s",
                  (row["id"],))
    problems = [] if target else [f"Order {row['id']} is {row['status']}: there is no next kitchen step."]
    return {"orderId": row["id"], "status": row["status"], "target": target, "targetLabel": STEP_LABELS.get(target, target),
            "fulfillment": row["fulfillment"], "slot": row["slot"],
            "items": ", ".join(f"{l['qty']}× {l['name']}" for l in lines)[:160],
            "missing": [], "problems": problems, "ready": not problems, "notes": []}


def quote_cart(user: dict, p: dict) -> dict:
    items = _items(p["lines"])
    lines, problems, subtotal = _priced_lines(p["lines"], items)
    vendors = list(dict.fromkeys(l["vendorName"] for l in lines))
    if len(vendors) > 1:
        problems.append("A cart holds food from one cafeteria. Add these separately.")
    return {"lines": lines, "subtotal": money(subtotal), "vendorName": vendors[0] if vendors else None,
            "missing": [], "problems": problems, "ready": not problems,
            "notes": ["Your cart keeps one cafeteria's food. If it holds another cafeteria's, J-Eats asks first."]}


def _quote(user: dict, kind: str, p: dict) -> dict:
    return {"place_order": quote_order, "add_to_cart": quote_cart, "complaint": quote_complaint,
            "job_action": quote_job, "order_step": quote_step}[kind](user, p)


# ---------------------------------------------------------------- prepare (tools)
def prepare(user: dict, conversation_id: str | None, kind: str, a: dict) -> tuple[dict, list]:
    """Validate and store a proposal. Returns (result for Gemini, refs)."""
    role = user["role"]
    if kind in ("place_order", "add_to_cart", "complaint") and role != "customer":
        raise ActionError("Only customers can do that.")
    if kind == "job_action" and role != "courier":
        raise ActionError("Only riders can do that.")
    if kind == "order_step" and role != "cafeteria":
        raise ActionError("Only cafeteria staff can do that.")
    if kind == "place_order":
        payload = _order_payload(a)
    elif kind == "add_to_cart":
        payload = {"lines": _clean_lines(a.get("items"))}
    elif kind == "complaint":
        cat = a.get("category")
        if cat not in COMPLAINT_CATEGORIES:
            raise ActionError("category must be one of " + ", ".join(COMPLAINT_CATEGORIES) + ".")
        payload = {"orderId": str(a.get("order_id") or "").strip().upper()[:20], "category": cat,
                   "description": " ".join(str(a.get("description") or "").split())[:1000]}
    elif kind == "job_action":
        if a.get("action") not in JOB_ACTIONS:
            raise ActionError("action must be accept, decline, release or pickup.")
        if not bridge.ID.match(str(a.get("job_id") or "")):
            raise ActionError("job_id is required.")
        payload = {"jobId": a["job_id"], "action": a["action"]}
        if a.get("pickup_token"):
            payload["pickupToken"] = str(a["pickup_token"])[:10]
    else:
        payload = {"orderId": str(a.get("order_id") or "").strip().upper()[:20]}
    quote = _quote(user, kind, payload)
    row = _store(user, conversation_id, kind, payload, quote)
    out = {"actionId": row["id"], "kind": kind, "ready": quote["ready"], "missing": quote["missing"],
           "problems": quote["problems"],
           "note": "Prepared, NOT done. The user must press Confirm on the card. Never say it is done."}
    if kind == "place_order":
        out.update(subtotal=quote["subtotal"], riderFee=quote["riderFee"], slot=quote["slot"],
                   fulfillment=quote["fulfillment"], payment=quote["payment"],
                   availableSlots=[s["id"] for s in quote["options"]["slots"] if s["available"]][:6],
                   items=[{"name": l["name"], "quantity": l["quantity"]} for l in quote["lines"]])
    return out, [("action", row["id"])]


# ---------------------------------------------------------------- card
def card(row: dict) -> dict:
    quote, result = _load(row, "quote_json"), _load(row, "result_json")
    out = {"kind": "action", "id": row["id"], "actionKind": row["kind"], "status": row["status"],
           "title": TITLES.get(row["kind"], "Action"), "quote": quote, "result": result or None,
           "expiresAt": row["expires_at"].strftime("%Y-%m-%dT%H:%M:%S.000Z") if row.get("expires_at") else None,
           "editable": row["kind"] in ("place_order", "add_to_cart", "complaint") and row["status"] == "proposed"}
    return out


def cards_for_ids(user: dict, ids: list[str]) -> list[dict]:
    if not ids:
        return []
    ph = ", ".join(["%s"] * len(ids))
    rows = {r["id"]: r for r in query(f"SELECT * FROM ai_actions WHERE user_id = %s AND id IN ({ph})", (user["id"], *ids))}
    now = utcnow()
    out = []
    for i in ids:
        r = rows.get(i)
        if not r:
            continue
        if r["status"] == "proposed" and r["expires_at"] <= now:
            r["status"] = "expired"
        out.append(card(r))
    return out


# ---------------------------------------------------------------- update, cancel
def update(user: dict, action_id: str, changes) -> dict:
    row = _row(user, action_id)
    if row["status"] != "proposed":
        raise AssistantError("This action can't be changed any more.", code="not_editable", status=409)
    if not isinstance(changes, dict):
        raise AssistantError("Send the changes as an object.", code="invalid")
    payload = _load(row, "payload_json")
    try:
        if row["kind"] == "place_order":
            if "quantities" in changes and isinstance(changes["quantities"], dict):
                lines = []
                for l in payload["lines"]:
                    q = changes["quantities"].get(l["itemId"], l["quantity"])
                    if int(q) > 0:
                        lines.append({**l, "quantity": int(q)})
                changes = {**changes, "lines": lines}
            allowed = {k: v for k, v in changes.items() if k in (
                "lines", "fulfillment", "slot", "payment", "addressId", "dropLocationId", "destination", "date",
                "preOrder", "building", "currentLocation")}
            payload = _order_payload(allowed, payload)
        elif row["kind"] == "add_to_cart" and isinstance(changes.get("quantities"), dict):
            payload["lines"] = _clean_lines([{**l, "quantity": int(changes["quantities"].get(l["itemId"], l["quantity"]))}
                                             for l in payload["lines"]
                                             if int(changes["quantities"].get(l["itemId"], l["quantity"])) > 0])
        elif row["kind"] == "complaint":
            if changes.get("category") in COMPLAINT_CATEGORIES:
                payload["category"] = changes["category"]
            if isinstance(changes.get("description"), str):
                payload["description"] = " ".join(changes["description"].split())[:1000]
        else:
            raise AssistantError("This action can't be changed.", code="not_editable", status=409)
    except (TypeError, ValueError):
        raise AssistantError("Those changes aren't valid.", code="invalid") from None
    quote = _quote(user, row["kind"], payload)
    with transaction() as tx:
        tx.execute("""UPDATE ai_actions SET payload_json = %s, quote_json = %s, updated_at = %s
                          WHERE id = %s AND user_id = %s AND status = 'proposed'""",
                       (json.dumps(payload), json.dumps(quote, default=str), utcnow(), row["id"], user["id"]))
    return card(query_one("SELECT * FROM ai_actions WHERE id = %s", (row["id"],)))


def cancel(user: dict, action_id: str) -> dict:
    row = _row(user, action_id)
    if row["status"] == "proposed":
        with transaction() as tx:
            tx.execute("UPDATE ai_actions SET status = 'cancelled', updated_at = %s, completed_at = %s "
                       "WHERE id = %s AND user_id = %s AND status = 'proposed'", (utcnow(), utcnow(), row["id"], user["id"]))
            log_event(tx, "info", f"Joe action {row['id']} ({row['kind']}) cancelled by {user['id']}")
    return card(query_one("SELECT * FROM ai_actions WHERE id = %s", (row["id"],)))


# ---------------------------------------------------------------- confirm
def _finish(row: dict, status: str, result: dict) -> None:
    with transaction() as tx:
        tx.execute("UPDATE ai_actions SET status = %s, result_json = %s, updated_at = %s, completed_at = %s WHERE id = %s",
                   (status, json.dumps(result, default=str), utcnow(), utcnow(), row["id"]))
        log_event(tx, "info" if status == "succeeded" else "warn",
                  f"Joe action {row['id']} ({row['kind']}) {status} for {row['user_id']}"
                  + (f": {result.get('message')}" if status == "failed" and result.get("message") else ""))


def _run_order(user: dict, row: dict, payload: dict, quote: dict) -> tuple[str, dict]:
    body = {"lines": [{"itemId": l["itemId"], "quantity": l["quantity"], "spice": l["spice"]} for l in payload["lines"]],
            "fulfillment": payload["fulfillment"], "payment": payload["payment"], "slot": payload["slot"],
            "destination": payload.get("destination") or "", "notes": payload.get("notes") or "",
            "preOrder": bool(payload.get("preOrder")), "scheduledFor": payload.get("scheduledFor")}
    if payload.get("addressId"):
        body["addressId"] = payload["addressId"]
    if payload.get("dropLocationId"):
        body["dropLocationId"] = payload["dropLocationId"]
    drop = quote.get("drop") or {}
    if payload["fulfillment"] == "delivery" and (payload.get("building") or payload.get("currentLocation")):
        # Building or current location: the rider's drop point, resolved again by POST /api/orders (dropoffs.py).
        if drop.get("dropLocationId"):
            body["dropLocationId"] = drop["dropLocationId"]
        elif drop.get("dropPin"):
            body["dropPin"] = drop["dropPin"]
        body["destination"] = (drop.get("name") or quote.get("destination") or "")[:160]
    if payload["fulfillment"] == "delivery":
        body["expectedFee"] = quote.get("riderFee")  # the fee the card showed: a changed fee is refused (409)
    res = bridge.call("POST", "/api/orders", json=body)
    if not res.ok:
        return "failed", {"message": res.error, "httpStatus": res.status}
    ids = [o.get("id") for o in (res.data.get("orders") or [])] if isinstance(res.data, dict) else []
    ph = ", ".join(["%s"] * len(ids)) or "NULL"
    rows = query(f"SELECT id, status, total, payment_method, payment_status, fulfillment, slot FROM orders "
                 f"WHERE customer_id = %s AND id IN ({ph}) AND created_at >= %s",
                 (user["id"], *ids, row["confirmed_at"] - timedelta(seconds=5))) if ids else []
    if not rows or len(rows) != len(ids):
        return "failed", {"message": "J-Eats did not confirm the order. Check My Orders before trying again.",
                          "httpStatus": res.status}
    result = {"orders": [{"id": r["id"], "status": r["status"], "total": money(r["total"]),
                          "paymentStatus": r["payment_status"], "fulfillment": r["fulfillment"], "slot": r["slot"]}
                         for r in rows],
              "total": res.data.get("total"), "href": f"/customer/track?id={rows[0]['id']}"}
    if res.data.get("checkout"):
        result["checkout"] = res.data["checkout"]  # PayHere: the widget sends the user to pay, as checkout does
    if res.data.get("payAtCafeteriaBy"):
        result["payAtCafeteriaBy"] = res.data["payAtCafeteriaBy"]
    return "succeeded", result


def _run_complaint(user, row, payload, quote):
    res = bridge.call("POST", f"/api/orders/{payload['orderId']}/complaints",
                      json={"category": payload["category"], "description": payload["description"]})
    if not res.ok:
        return "failed", {"message": res.error, "httpStatus": res.status}
    cid = res.data.get("id") if isinstance(res.data, dict) else None
    saved = query_one("SELECT id, status FROM complaints WHERE id = %s AND customer_id = %s AND order_id = %s",
                      (cid, user["id"], payload["orderId"])) if cid else None
    if not saved:
        return "failed", {"message": "J-Eats did not confirm the report. Check My Orders.", "httpStatus": res.status}
    return "succeeded", {"complaintId": saved["id"], "status": saved["status"], "orderId": payload["orderId"],
                         "href": "/customer/orders"}


def _run_job(user, row, payload, quote):
    body = {"pickupToken": payload["pickupToken"]} if payload.get("pickupToken") else {}
    res = bridge.call("POST", f"/api/courier/jobs/{payload['jobId']}/{payload['action']}", json=body)
    if not res.ok:
        return "failed", {"message": res.error, "httpStatus": res.status}
    job = query_one("SELECT id, status, courier_id, order_id FROM courier_jobs WHERE id = %s", (payload["jobId"],))
    expect = {"accept": ("accepted", True), "pickup": ("picked", True), "release": ("open", False),
              "decline": (None, False)}[payload["action"]]
    ok = bool(job) and (
        (payload["action"] == "decline" and query_one("SELECT 1 AS x FROM job_declines WHERE job_id = %s AND courier_id = %s",
                                                      (payload["jobId"], user["id"])))
        or (payload["action"] != "decline" and job["status"] == expect[0]
            and (job["courier_id"] == user["id"]) == expect[1])
    )
    if not ok:
        return "failed", {"message": "J-Eats did not confirm that change. Check your jobs.", "httpStatus": res.status}
    return "succeeded", {"jobId": job["id"], "orderId": job["order_id"], "jobStatus": job["status"],
                         "href": "/courier/navigate" if payload["action"] in ("accept", "pickup") else "/courier/jobs"}


def _run_step(user, row, payload, quote):
    target = quote.get("target")
    res = bridge.call("POST", f"/api/cafeteria/orders/{payload['orderId']}/status", json={"status": target})
    if not res.ok:
        return "failed", {"message": res.error, "httpStatus": res.status}
    o = query_one("SELECT id, status FROM orders WHERE id = %s AND vendor_id = %s", (payload["orderId"], user.get("vendor_id")))
    if not o or o["status"] != target:
        return "failed", {"message": "J-Eats did not confirm that change. Check the order queue.", "httpStatus": res.status}
    return "succeeded", {"orderId": o["id"], "orderStatus": o["status"], "href": "/cafeteria/orders"}


def _run_cart(user, row, payload, quote):
    # The cart lives in the browser: the widget adds these server-priced lines to it.
    return "succeeded", {"clientAction": "add_to_cart", "lines": quote["lines"], "href": "/customer/pre-orders"}


RUNNERS = {"place_order": _run_order, "complaint": _run_complaint, "job_action": _run_job,
           "order_step": _run_step, "add_to_cart": _run_cart}


def confirm(user: dict, action_id: str) -> dict:
    row = _row(user, action_id)
    if row["status"] in ("succeeded", "failed"):
        return card(row)  # a repeated click: the recorded outcome, nothing runs again
    if row["status"] != "proposed":
        raise AssistantError("This action is no longer waiting for confirmation.", code=f"action_{row['status']}",
                             status=409)
    payload = _load(row, "payload_json")
    quote = _quote(user, row["kind"], payload)  # fresh: the card may be minutes old
    if not quote["ready"]:
        with transaction() as tx:
            tx.execute("UPDATE ai_actions SET quote_json = %s, updated_at = %s WHERE id = %s",
                       (json.dumps(quote, default=str), utcnow(), row["id"]))
        missing = ", ".join(m for m in quote["missing"])
        raise AssistantError(" ".join(quote["problems"]) or f"Some details are still missing: {missing}.",
                             code="action_not_ready", status=409)
    now = utcnow()
    with transaction() as tx:
        with tx.conn.cursor() as cur:
            claimed = cur.execute("""UPDATE ai_actions SET status = 'running', confirmed_at = %s, updated_at = %s,
                                            quote_json = %s
                                     WHERE id = %s AND user_id = %s AND status = 'proposed' AND expires_at > %s""",
                                  (now, now, json.dumps(quote, default=str), row["id"], user["id"], now))
        if claimed == 1:
            log_event(tx, "info", f"Joe action {row['id']} ({row['kind']}) confirmed by {user['id']}")
    if claimed != 1:
        return card(_row(user, action_id))
    row["confirmed_at"] = now
    try:
        status, result = RUNNERS[row["kind"]](user, row, payload, quote)
    except bridge.BridgeError as exc:
        status, result = "failed", {"message": str(exc)}
    except Exception:  # noqa: BLE001 - recorded as failed; never left 'running'
        status, result = "failed", {"message": "J-Eats could not finish that. Nothing was confirmed; check before retrying."}
        _finish(row, status, result)
        raise
    _finish(row, status, result)
    final = query_one("SELECT * FROM ai_actions WHERE id = %s", (row["id"],))
    _note_in_conversation(user, final, status, result)
    return card(final)


def _note_in_conversation(user: dict, row: dict, status: str, result: dict) -> None:
    """Joe's verified report in the chat, so the conversation (and Gemini's history) knows what happened."""
    if not row.get("conversation_id"):
        return
    conv = query_one("SELECT * FROM ai_conversations WHERE id = %s AND user_id = %s", (row["conversation_id"], user["id"]))
    if not conv:
        return
    text, refs = outcome_text(row["kind"], status, result)
    conversations.add_exchange(conv, f"Confirm: {TITLES.get(row['kind'], 'action')}", text,
                               refs=refs + [{"kind": "action", "id": row["id"]}])


def outcome_text(kind: str, status: str, result: dict) -> tuple[str, list[dict]]:
    if status != "succeeded":
        return f"That didn't go through: {result.get('message') or 'J-Eats refused it.'}", []
    if kind == "place_order":
        orders = result.get("orders") or []
        ids = ", ".join(o["id"] for o in orders)
        extra = " Finish the card payment to confirm it." if result.get("checkout") else ""
        return (f"Done. J-Eats placed order {ids} and shows it as {orders[0]['status'] if orders else 'placed'}."
                f"{extra} You can track it on Track Order."), [{"kind": "order", "id": o["id"]} for o in orders]
    if kind == "complaint":
        return (f"Your report for {result.get('orderId')} was sent. A J-Eats admin will answer in My Orders.",
                [{"kind": "order", "id": result.get("orderId")}])
    if kind == "job_action":
        return f"Done. Job {result.get('jobId')} is now {result.get('jobStatus')}.", []
    if kind == "order_step":
        return f"Done. Order {result.get('orderId')} is now {result.get('orderStatus')}.", []
    if kind == "add_to_cart":
        return "Added to your cart. Open the cart to check out.", []
    return "Done.", []
