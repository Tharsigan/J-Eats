"""The answer contract: Gemini chooses ids, J-Eats supplies every value.

Gemini finishes by calling `answer(reply, refs, follow_ups, language)`. Before
anything reaches the user:

1. Allowed refs. A ref is kept only if its (kind, id) came back from a tool in
   this request, or was shown earlier in this conversation (refs_json).
   Anything else is dropped and counted as `invented_ref`.
2. Re-read. Every kept ref (and every id a placeholder names) is read again
   from MariaDB with the owner rule of its tool: orders with customer_id = me,
   wallet and payments with user_id = me.
3. Cards are built only from those records. A sold-out item shows sold out
   whatever Gemini wrote.
4. Placeholders in the text ({{price:ID}}, {{status:ORDER}}, {{total:ORDER}},
   {{balance}}, {{wait:VENDOR}}, {{name:ID}}, {{fee:delivery_fee}}) are filled
   from those records. A placeholder that cannot be filled takes its whole
   sentence with it.
5. Backstop. A sentence that still writes a money amount (Rs. 450, LKR 450,
   450 rupees) that the user did not type, or states an order's status next to
   an order id outside a placeholder, is removed (`raw_value`).

Nothing Gemini writes changes a card or a placeholder's value.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import catalog
import payments
from common import money, rs, settings
from db import query, query_one
from kitchen_queue import live_queues
from order_views import orders_json
from courier_views import courier_stats
from wallet_views import wallet_json

CARD_KINDS = ("item", "order", "vendor", "wallet", "payment", "action", "stats", "jobs", "kitchen")
SNAPSHOT_KINDS = ("stats", "jobs", "kitchen")  # built by a tool this request; stored with the message
EARNINGS_FIELDS = ("today", "week", "balance", "pendingPayout")
MAX_CARDS = 6
MAX_FOLLOW_UPS = 3
# When Joe recommended food but suggested no next step, offer these (the plan's "not enough to go on" chips).
DEFAULT_FOOD_FOLLOW_UPS = {
    "en": ["Under Rs. 500", "Vegetarian only", "Shortest wait"],
    "ta": ["500 ரூபாய்க்குள்", "சைவம் மட்டும்", "குறைந்த காத்திருப்பு"],
    "si": ["රු. 500ට අඩු", "නිර්මාංශ පමණයි", "අඩුම පොරොත්තුව"],
}

STATUS_LABELS = {
    "placed": "placed", "accepted": "accepted", "preparing": "being prepared", "ready": "ready",
    "out_for_delivery": "out for delivery", "delivered": "delivered", "cancelled": "cancelled",
}

PLACEHOLDER = re.compile(r"\{\{\s*([a-z_]+)\s*(?::\s*([A-Za-z0-9_\-]+)\s*)?\}\}")
# Money written as text: "Rs. 450", "Rs 1,200", "LKR 450", "450 LKR", "450 rupees", "450/-", Tamil/Sinhala "ரூ." / "රු."
MONEY = re.compile(
    r"(?:\b(?:rs\.?|lkr)\s*\d[\d,]*(?:\.\d+)?)|(?:\d[\d,]*(?:\.\d+)?\s*(?:lkr\b|rupees?\b|/-))"
    r"|(?:(?:ரூ|රු)\.?\s*\d[\d,]*)",
    re.IGNORECASE,
)
ORDER_ID = re.compile(r"\bJE-\d+\b", re.IGNORECASE)
STATUS_WORDS = re.compile(
    r"\b(placed|accepted|preparing|being prepared|ready|out for delivery|delivered|cancell?ed)\b", re.IGNORECASE
)
# "Rs. 450" and "e.g. rice" do not end a sentence.
SENTENCE_END = re.compile(r"(?<=[.!?।])(?<![Rr]s\.)(?<!e\.g\.)(?<!ரூ\.)(?<!රු\.)\s+")
SENTINEL = "⁣"  # invisible marker around filled values while the backstop runs


@dataclass
class Result:
    reply: str
    language: str
    cards: list[dict] = field(default_factory=list)
    refs: list[dict] = field(default_factory=list)  # what is stored in refs_json
    actions: list[dict] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    sources: list[dict] = field(default_factory=list)
    events: list[str] = field(default_factory=list)  # invented_ref, raw_value, bad_placeholder


# ---------------------------------------------------------------- records
class Records:
    """Re-reads refs from MariaDB for one user, with each tool's owner rule."""

    def __init__(self, user: dict):
        self.user = user
        self.items: dict[str, dict] = {}
        self.vendors: dict[str, dict] = {}
        self.orders: dict[str, dict] = {}
        self.payments: dict[str, dict] = {}
        self.wallet: dict | None = None
        self.earnings: dict | None = None
        self.facts: dict[str, str] = {}

    def load(self, refs: set[tuple[str, str]]) -> None:
        ids = {k: sorted({i for kind, i in refs if kind == k}) for k in CARD_KINDS}
        if ids["item"]:
            for row in catalog.find_items(query, item_ids=ids["item"][:20], available_only=False, limit=20):
                self.items[row["id"]] = row
        if ids["vendor"]:
            ph = ", ".join(["%s"] * len(ids["vendor"]))
            rows = query(f"SELECT * FROM vendors WHERE id IN ({ph})", tuple(ids["vendor"]))
            queues = live_queues(query, rows) if rows else {}
            for row in rows:
                self.vendors[row["id"]] = {**catalog.vendor_json(row), **{
                    k: queues[row["id"]][k] for k in ("queueLength", "waitMinutes")}}
        if ids["order"] and self.user["role"] == "customer":
            ph = ", ".join(["%s"] * len(ids["order"]))
            rows = query(f"SELECT * FROM orders WHERE customer_id = %s AND id IN ({ph})",
                         (self.user["id"], *ids["order"]))
            for o in orders_json(rows):
                self.orders[o["id"]] = o
        if ids["payment"]:
            ph = ", ".join(["%s"] * len(ids["payment"]))
            rows = query(f"SELECT * FROM payments WHERE user_id = %s AND ref IN ({ph})",
                         (self.user["id"], *ids["payment"]))
            for p in rows:
                self.payments[p["ref"]] = payments.payment_json(p)
        if ("wallet", self.user["id"]) in refs and self.user["role"] in ("customer", "courier"):
            self.wallet = wallet_json(self.user["id"])
        if ("earnings", self.user["id"]) in refs and self.user["role"] == "courier":
            self.earnings = courier_stats(self.user["id"])


# ---------------------------------------------------------------- placeholders
def _fill(name: str, ident: str | None, rec: Records, allowed: set[tuple[str, str]]) -> str | None:
    """The value for one placeholder, or None when it cannot be filled from an allowed record."""
    if name == "price" and ident in rec.items and ("item", ident) in allowed:
        return rs(rec.items[ident]["price"])
    if name in ("status", "total") and ident and ident.upper() in rec.orders and ("order", ident.upper()) in allowed:
        o = rec.orders[ident.upper()]
        return STATUS_LABELS.get(o["status"], o["status"]) if name == "status" else rs(o["total"])
    if name == "balance" and rec.wallet is not None:
        return rs(rec.wallet["balance"])
    if name == "wait" and ident in rec.vendors and ("vendor", ident) in allowed:
        return f"{rec.vendors[ident]['waitMinutes']} min"
    if name == "fee" and ident in ("delivery_fee", "rider_payout") and ("setting", ident) in allowed:
        return rs(settings()[ident])
    if name == "earnings" and ident in EARNINGS_FIELDS and rec.earnings is not None:
        return rs(rec.earnings[ident])
    if name == "stat" and ident and ident in rec.facts and ("stat", ident) in allowed:
        return rec.facts[ident]
    if name == "name" and ident:
        if ident in rec.items and ("item", ident) in allowed:
            return rec.items[ident]["name"]
        if ident in rec.vendors and ("vendor", ident) in allowed:
            return rec.vendors[ident]["name"]
        if ident.upper() in rec.orders and ("order", ident.upper()) in allowed:
            return ident.upper()
    return None


def _placeholder_refs(text: str, user: dict) -> set[tuple[str, str]]:
    """Which records the text's placeholders need loaded."""
    need = set()
    for m in PLACEHOLDER.finditer(text):
        name, ident = m.group(1), m.group(2)
        if name == "price" and ident:
            need.add(("item", ident))
        elif name in ("status", "total") and ident:
            need.add(("order", ident.upper()))
        elif name == "wait" and ident:
            need.add(("vendor", ident))
        elif name == "balance":
            need.add(("wallet", user["id"]))
        elif name == "earnings":
            need.add(("earnings", user["id"]))
        elif name == "name" and ident:
            need |= {("item", ident), ("vendor", ident), ("order", ident.upper())}
    return need


def _number(text: str) -> str:
    """'Rs. 1,200.00' -> '1200'"""
    m = re.search(r"\d[\d,]*(?:\.\d+)?", text)
    if not m:
        return ""
    n = m.group().replace(",", "")
    return n[:-3] if n.endswith(".00") else n


def _sentences(line: str) -> list[str]:
    return [s for s in SENTENCE_END.split(line) if s.strip()]


def _clean_text(text: str, rec: Records, allowed: set[tuple[str, str]], user_text: str,
                events: list[str]) -> str:
    user_amounts = {_number(a) for a in re.findall(r"\d[\d,]*(?:\.\d+)?", user_text)}
    out_lines = []
    for line in text.replace("\r", "").split("\n"):
        kept = []
        for sentence in _sentences(line):
            bad = False

            def sub(m):
                nonlocal bad
                value = _fill(m.group(1), m.group(2), rec, allowed)
                if value is None:
                    bad = True
                    return ""
                return SENTINEL + value + SENTINEL

            filled = PLACEHOLDER.sub(sub, sentence)
            if bad:
                events.append("bad_placeholder")
                continue
            raw = re.sub(f"{SENTINEL}[^{SENTINEL}]*{SENTINEL}", " ", filled)
            if "{{" in raw or "}}" in raw:  # a placeholder Gemini wrote wrongly
                events.append("bad_placeholder")
                continue
            amounts = [_number(a) for a in MONEY.findall(raw)]
            if any(a and a not in user_amounts for a in amounts):
                events.append("raw_value")
                continue
            if ORDER_ID.search(raw) and STATUS_WORDS.search(raw) and "{{" not in sentence:
                events.append("raw_value")
                continue
            kept.append(filled.replace(SENTINEL, ""))
        if kept or not line.strip():
            out_lines.append(" ".join(kept) if kept else "")
    text = "\n".join(out_lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# ---------------------------------------------------------------- cards and actions
def _item_card(row: dict, role: str) -> dict:
    orderable = bool(row["available"]) and row["stock"] > 0 and bool(row.get("vendor_open", True))
    return {
        "kind": "item", "id": row["id"], "name": row["name"], "vendorId": row["vendor_id"],
        "vendorName": row.get("vendor_name"), "category": row["category"], "price": money(row["price"]),
        "image": row.get("image_url") or catalog.DEFAULT_IMAGE, "available": orderable,
        "dietTags": row.get("diet_tags", []), "allergens": row.get("allergens") or "",
        "rating": float(row["rating"]),
        "href": f"/customer/food/{row['id']}" if role == "customer" else f"/food/{row['id']}",
    }


def _order_card(o: dict) -> dict:
    return {"kind": "order", "id": o["id"], "vendorName": o.get("vendorName"), "status": o["status"],
            "total": o["total"], "fulfillment": o.get("fulfillment"), "paymentStatus": o.get("paymentStatus"),
            "placedAt": o.get("placedAt"), "href": f"/customer/track?id={o['id']}"}


def _vendor_card(v: dict, role: str) -> dict:
    return {"kind": "vendor", "id": v["id"], "name": v["name"], "location": v.get("location"),
            "openNow": v.get("openNow"), "closesAt": v.get("closesAt"), "queueLength": v.get("queueLength"),
            "waitMinutes": v.get("waitMinutes"),
            "href": f"/customer/explore?q={v['name']}" if role == "customer" else None}


def _wallet_card(w: dict, role: str) -> dict:
    return {"kind": "wallet", "id": "wallet", "balance": w["balance"],
            "href": "/customer/wallet" if role == "customer" else "/courier/earnings"}


def _payment_card(p: dict) -> dict:
    return {"kind": "payment", "id": p.get("ref"), "purpose": p.get("purpose"), "amount": p.get("amount"),
            "status": p.get("status"), "createdAt": p.get("createdAt")}


# Buttons Joe may show: the server picks them, Gemini cannot add a link.
ACTIONS = {
    "customer": {
        "order": {"label": "Open my orders", "href": "/customer/orders"},
        "wallet": {"label": "Open wallet", "href": "/customer/wallet"},
        "item": {"label": "Browse food", "href": "/customer/explore"},
    },
    "courier": {"wallet": {"label": "Open earnings", "href": "/courier/earnings"},
                "job": {"label": "Open my jobs", "href": "/courier/jobs"}},
    "cafeteria": {"kitchen": {"label": "Open order queue", "href": "/cafeteria/queue"}},
    "admin": {"stats": {"label": "Open reports", "href": "/admin/analytics"},
              "issues": {"label": "Open complaints", "href": "/admin/complaints"}},
}
ACTIONS["courier"]["deliveries"] = {"label": "Open active delivery", "href": "/courier/navigate"}
ACTIONS["cafeteria"]["orders"] = {"label": "Open orders", "href": "/cafeteria/orders"}
ACTIONS["customer"]["cart"] = {"label": "Open cart", "href": "/customer/pre-orders"}
ALLOWED_PATHS = {a["href"] for role in ACTIONS.values() for a in role.values()}


def _actions(role: str, kinds: set[str], tools_used: list[str]) -> list[dict]:
    table = ACTIONS.get(role, {})
    out = []
    for kind in ("order", "wallet", "item"):
        if kind in kinds and kind in table:
            out.append(table[kind])
    if "get_my_active_job" in tools_used and "job" in table:
        out.append(table["job"])
    if "get_my_kitchen_summary" in tools_used and "kitchen" in table:
        out.append(table["kitchen"])
    if {"get_my_deliveries", "get_available_jobs"} & set(tools_used) and "job" in table:
        out.append(table["job"] if "get_available_jobs" in tools_used else table["deliveries"])
    if {"get_incoming_orders", "get_kitchen_order"} & set(tools_used) and "orders" in table:
        out.append(table["orders"])
    if "get_cart" in tools_used and "cart" in table:
        out.append(table["cart"])
    if {"get_platform_stats", "get_delivery_stats", "get_user_activity"} & set(tools_used) and "stats" in table:
        out.append(table["stats"])
    if "get_operational_issues" in tools_used and "issues" in table:
        out.append(table["issues"])
    return [a for a in out if a["href"] in ALLOWED_PATHS][:2]


# ---------------------------------------------------------------- entry points
def _clean_follow_ups(raw) -> list[str]:
    out = []
    for f in raw or []:
        if not isinstance(f, str):
            continue
        f = PLACEHOLDER.sub("", f)
        f = re.sub(r"[{}<>\[\]]", "", " ".join(f.split())).strip()
        if 2 <= len(f) <= 90 and f not in out:
            out.append(f)
    return out[:MAX_FOLLOW_UPS]


def build(user: dict, args: dict, *, allowed: set[tuple[str, str]], user_text: str,
          tools_used: list[str], sources: list[dict], facts: dict | None = None,
          snapshots: dict | None = None, created_actions: list[str] | None = None) -> Result:
    """Turn Gemini's (or the router's) `answer` call into what the user sees.

    facts: {key: formatted value} from this request's tools, for {{stat:key}} placeholders.
    snapshots: {(kind, id): card} built by this request's tools (stats, jobs, kitchen).
    created_actions: action ids prepared in this request. Their cards are always shown, whether or
    not Gemini referred to them: the user can't confirm an action they can't see.
    """
    snapshots = snapshots or {}
    reply = args.get("reply") if isinstance(args.get("reply"), str) else ""
    language = args.get("language") if args.get("language") in ("en", "ta", "si") else "en"
    events: list[str] = []

    wanted: list[tuple[str, str]] = []
    for r in args.get("refs") or []:
        if not isinstance(r, dict) or r.get("kind") not in CARD_KINDS or not isinstance(r.get("id"), str):
            continue
        kind, ident = r["kind"], r["id"].strip()
        if kind == "order":
            ident = ident.upper()
        if kind == "wallet":
            ident = user["id"]
        if (kind, ident) not in allowed:
            events.append("invented_ref")
            continue
        if (kind, ident) not in wanted:
            wanted.append((kind, ident))

    for aid in created_actions or []:
        if ("action", aid) not in wanted:
            wanted.append(("action", aid))
    for key in snapshots:
        if key not in wanted and len(wanted) < MAX_CARDS:
            wanted.append(key)

    rec = Records(user)
    rec.facts = dict(facts or {})
    rec.load(set(wanted) | (_placeholder_refs(reply, user) & allowed))
    text = _clean_text(reply, rec, allowed, user_text, events)
    action_cards = {c["id"]: c for c in _action_cards(user, [i for k, i in wanted if k == "action"])}

    cards, stored = [], []
    for kind, ident in wanted:
        card = None
        if kind == "item" and ident in rec.items:
            card = _item_card(rec.items[ident], user["role"])
        elif kind == "order" and ident in rec.orders:
            card = _order_card(rec.orders[ident])
        elif kind == "vendor" and ident in rec.vendors:
            card = _vendor_card(rec.vendors[ident], user["role"])
        elif kind == "wallet" and rec.wallet is not None:
            card = _wallet_card(rec.wallet, user["role"])
        elif kind == "payment" and ident in rec.payments:
            card = _payment_card(rec.payments[ident])
        elif kind == "action" and ident in action_cards:
            card = action_cards[ident]
        elif kind in SNAPSHOT_KINDS and (kind, ident) in snapshots:
            card = snapshots[(kind, ident)]
        if card and len(cards) < MAX_CARDS:
            cards.append(card)
            extra = {"data": card} if kind in SNAPSHOT_KINDS else ({"name": card["name"]} if card.get("name") else {})
            stored.append({"kind": kind, "id": ident, **extra})

    if not text:
        text = "Here is what I found." if cards else "Sorry, I couldn't put together a reliable answer. Please try asking another way."
    return Result(
        reply=text[:4000], language=language, cards=cards, refs=stored,
        actions=_actions(user["role"], {c["kind"] for c in cards}, tools_used),
        suggestions=_clean_follow_ups(args.get("follow_ups"))
        or (DEFAULT_FOOD_FOLLOW_UPS[language] if "recommend_food" in tools_used else []),
        sources=sources[:4], events=events,
    )


def _action_cards(user: dict, ids: list[str]) -> list[dict]:
    from . import actions
    return actions.cards_for_ids(user, ids)


def cards_for(user: dict, stored_refs: list[dict]) -> list[dict]:
    """Cards for a saved Joe message, rebuilt from the database now (GET conversation).

    Stats, jobs and kitchen cards are snapshots: they show the numbers as they were (with their time)."""
    refs, snaps = [], {}
    for r in stored_refs or []:
        if isinstance(r, dict) and r.get("kind") in CARD_KINDS and isinstance(r.get("id"), str):
            refs.append((r["kind"], user["id"] if r["kind"] == "wallet" else r["id"]))
            if r["kind"] in SNAPSHOT_KINDS and isinstance(r.get("data"), dict):
                snaps[(r["kind"], r["id"])] = r["data"]
    rec = Records(user)
    rec.load(set(refs))
    action_cards = {c["id"]: c for c in _action_cards(user, [i for k, i in refs if k == "action"])}
    cards = []
    for kind, ident in refs:
        if kind == "action" and ident in action_cards:
            cards.append(action_cards[ident])
            continue
        if kind in SNAPSHOT_KINDS and (kind, ident) in snaps:
            cards.append(snaps[(kind, ident)])
            continue
        if kind == "item" and ident in rec.items:
            cards.append(_item_card(rec.items[ident], user["role"]))
        elif kind == "order" and ident in rec.orders:
            cards.append(_order_card(rec.orders[ident]))
        elif kind == "vendor" and ident in rec.vendors:
            cards.append(_vendor_card(rec.vendors[ident], user["role"]))
        elif kind == "wallet" and rec.wallet is not None:
            cards.append(_wallet_card(rec.wallet, user["role"]))
        elif kind == "payment" and ident in rec.payments:
            cards.append(_payment_card(rec.payments[ident]))
    return cards[:MAX_CARDS]


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)

