"""Joe 2.0 context: which page the user is on, what is in their cart, and a short memory of the
older part of a long conversation. All deterministic: no Gemini call.

Page awareness uses only the page *path* (already sent by Joe 1) mapped to a page kind from an
allow-list. No page content is sent to Gemini. The cart arrives as item ids and quantities only.
"""
from __future__ import annotations

import re

from flask import g

PAGE_KINDS: list[tuple[str, str]] = [
    (r"^/customer/pre-orders", "cart"),
    (r"^/customer/track", "track"),
    (r"^/customer/orders", "orders"),
    (r"^/customer/wallet", "wallet"),
    (r"^/customer/(food|explore|map)|^/(food|explore)", "food"),
    (r"^/customer", "customer_home"),
    (r"^/courier/jobs", "rider_jobs"),
    (r"^/courier/(navigate|map)", "rider_delivery"),
    (r"^/courier/earnings", "rider_earnings"),
    (r"^/courier", "rider_dashboard"),
    (r"^/cafeteria/(orders|queue)", "kitchen_orders"),
    (r"^/cafeteria/menu", "kitchen_menu"),
    (r"^/cafeteria/earnings", "kitchen_sales"),
    (r"^/cafeteria", "cafeteria_dashboard"),
    (r"^/admin/analytics", "admin_reports"),
    (r"^/admin/complaints|^/admin/delivery-problems", "admin_issues"),
    (r"^/admin", "admin_dashboard"),
]

# Page-aware suggestions: (greeting, [chips]) per page kind, in English and Tamil.
HINTS: dict[str, dict[str, tuple[str, list[str]]]] = {
    "cart": {"en": ("Your cart is open. Want me to check the total or help you order?",
                    ["What's in my cart?", "Help me complete my order", "Which slots are free?"]),
             "ta": ("உங்கள் கூடை திறந்துள்ளது. மொத்தத்தைச் சரிபார்க்கவா?",
                    ["என் கூடையில் என்ன உள்ளது?", "ஆர்டர் செய்ய உதவுங்கள்"])},
    "food": {"en": ("Looking for something to eat? I can recommend food for your budget.",
                    ["Suggest food under Rs. 400", "What's available now?", "Vegetarian options"]),
             "ta": ("என்ன சாப்பிடலாம்? உங்கள் பட்ஜெட்டுக்கு ஏற்ற உணவைப் பரிந்துரைக்கிறேன்.",
                    ["400 ரூபாய்க்குள் உணவு", "இப்போது என்ன கிடைக்கும்?"])},
    "track": {"en": ("Want an update on your order?", ["Where is my order?", "Can I still cancel?"]),
              "ta": ("உங்கள் ஆர்டர் நிலையைப் பார்க்கவா?", ["என் ஆர்டர் எங்கே?"])},
    "orders": {"en": ("I can check an order or help you report a problem.",
                      ["Track my latest order", "Show my order history", "Report a problem with an order"]),
               "ta": ("ஆர்டரைச் சரிபார்க்க உதவுகிறேன்.", ["என் ஆர்டர்கள்"])},
    "wallet": {"en": ("Questions about your wallet or a payment?", ["What's my wallet balance?", "How do top-ups work?"]),
               "ta": ("பணப்பை பற்றி கேள்விகள்?", ["என் பணப்பை இருப்பு என்ன?"])},
    "customer_home": {"en": ("Hungry? I can find food, place an order or track one.",
                             ["Recommend something under Rs. 500", "Track my order", "What's open now?"]),
                      "ta": ("பசிக்கிறதா? உணவைக் கண்டுபிடிக்க உதவுகிறேன்.", ["500 ரூபாய்க்குள் உணவு", "என் ஆர்டர் எங்கே?"])},
    "rider_dashboard": {"en": ("Would you like to check your available deliveries?",
                               ["Show available jobs", "My live deliveries", "How much have I earned today?"]),
                        "ta": ("கிடைக்கும் டெலிவரிகளைப் பார்க்கவா?", ["கிடைக்கும் வேலைகள்", "இன்று என் வருமானம்"])},
    "rider_jobs": {"en": ("Want me to list the jobs you can take?", ["Show available jobs", "My live deliveries"]),
                   "ta": ("எடுக்கக்கூடிய வேலைகளைக் காட்டவா?", ["கிடைக்கும் வேலைகள்"])},
    "rider_delivery": {"en": ("Need help with this delivery?", ["My live deliveries", "What if the customer isn't there?"]),
                       "ta": ("இந்த டெலிவரிக்கு உதவி வேண்டுமா?", ["என் டெலிவரிகள்"])},
    "rider_earnings": {"en": ("Questions about your earnings?", ["How much have I earned this week?", "How do payouts work?"]),
                       "ta": ("வருமானம் பற்றி கேள்விகள்?", ["இந்த வாரம் என் வருமானம்"])},
    "cafeteria_dashboard": {"en": ("Would you like a summary of today's orders?",
                                   ["Summarise today's orders", "Which items are low on stock?", "Today's sales"]),
                            "ta": ("இன்றைய ஆர்டர்களின் சுருக்கம் வேண்டுமா?", ["இன்றைய ஆர்டர்கள்", "இன்றைய விற்பனை"])},
    "kitchen_orders": {"en": ("Want me to go through the incoming orders?", ["Show incoming orders", "Summarise today's orders"]),
                       "ta": ("வரும் ஆர்டர்களைப் பார்க்கவா?", ["வரும் ஆர்டர்கள்"])},
    "kitchen_menu": {"en": ("Want a stock check?", ["Which items are low on stock?", "What sold most this week?"]),
                     "ta": ("இருப்பைச் சரிபார்க்கவா?", ["குறைந்த இருப்பு உணவுகள்"])},
    "kitchen_sales": {"en": ("Want a sales summary?", ["Today's sales", "Sales this week", "Most popular items this month"]),
                      "ta": ("விற்பனைச் சுருக்கம் வேண்டுமா?", ["இன்றைய விற்பனை"])},
    "admin_dashboard": {"en": ("Would you like to analyse today's platform activity?",
                               ["How many orders were placed today?", "What needs attention?", "Most popular food this week"]),
                        "ta": ("இன்றைய தளச் செயல்பாட்டைப் பகுப்பாய்வு செய்யவா?", ["இன்று எத்தனை ஆர்டர்கள்?"])},
    "admin_reports": {"en": ("Want a quick report?", ["Sales this week", "Delivery stats this week", "User activity this month"]),
                      "ta": ("விரைவான அறிக்கை வேண்டுமா?", ["இந்த வார விற்பனை"])},
    "admin_issues": {"en": ("Want a list of open issues?", ["What needs attention?", "Most common complaints"]),
                     "ta": ("திறந்த பிரச்சினைகள்?", ["கவனிக்க வேண்டியவை"])},
}
ROLE_HOME = {"customer": "customer_home", "courier": "rider_dashboard", "cafeteria": "cafeteria_dashboard",
             "admin": "admin_dashboard"}
ROLE_OF_KIND = {"customer": ("cart", "food", "track", "orders", "wallet", "customer_home"),
                "courier": ("rider_dashboard", "rider_jobs", "rider_delivery", "rider_earnings"),
                "cafeteria": ("cafeteria_dashboard", "kitchen_orders", "kitchen_menu", "kitchen_sales"),
                "admin": ("admin_dashboard", "admin_reports", "admin_issues")}


def page_kind(page: str | None, role: str) -> str:
    """The page kind for a path, limited to the user's own role's pages."""
    kind = None
    for pattern, k in PAGE_KINDS:
        if page and re.match(pattern, page):
            kind = k
            break
    if kind not in ROLE_OF_KIND.get(role, ()):
        kind = ROLE_HOME.get(role, "customer_home")
    return kind


def hint(user: dict, page: str | None, language: str = "en") -> dict:
    kind = page_kind(page, user["role"])
    table = HINTS.get(kind, {})
    greeting, chips = table.get(language) or table.get("en") or ("How can I help?", [])
    out = {"page": kind, "greeting": greeting, "suggestions": chips}
    cart = getattr(g, "joe_cart", None) or []
    if kind == "cart" and cart:
        n = sum(l["quantity"] for l in cart)
        out["greeting"] = (f"Your cart has {n} item{'s' if n != 1 else ''}. Would you like me to check the total?"
                           if language == "en" else f"உங்கள் கூடையில் {n} உணவுகள் உள்ளன. மொத்தத்தைச் சரிபார்க்கவா?")
    return out


def clean_cart(raw) -> list[dict]:
    """[{itemId, quantity}] from the widget: ids and counts only, at most 10 lines."""
    out = []
    if not isinstance(raw, list):
        return out
    for line in raw[:10]:
        if not isinstance(line, dict):
            continue
        item = str(line.get("itemId") or "").strip()
        try:
            qty = int(line.get("quantity"))
        except (TypeError, ValueError):
            continue
        if re.match(r"^[A-Za-z0-9_\-]{1,40}$", item) and 0 < qty <= 50:
            out.append({"itemId": item, "quantity": qty})
    return out


def summarize_older(exchanges: list[tuple[dict, dict]], payload) -> str:
    """A one-paragraph memory of exchanges that no longer fit the history window: what the user asked
    and what Joe showed (names and ids only, never prices). No Gemini call."""
    if not exchanges:
        return ""
    asked, shown = [], []
    for user_msg, reply in exchanges[-8:]:
        q = " ".join(user_msg["content"].split())
        asked.append(q[:70] + ("…" if len(q) > 70 else ""))
        for r in (payload(reply).get("refs") or [])[:4]:
            label = r.get("name") or r.get("id")
            if r.get("kind") in ("item", "order", "vendor") and label and label not in shown:
                shown.append(f"{label} ({r['kind']} {r['id']})" if r.get("name") else f"{r['kind']} {r['id']}")
    out = "Earlier in this conversation the user asked: " + "; ".join(asked) + "."
    if shown:
        out += " Joe showed: " + ", ".join(shown[:10]) + "."
    return out
