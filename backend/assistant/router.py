"""The deterministic router: common questions answered without Gemini.

Free-tier first. "Track my order", "what's my balance", "available jobs", "how many orders today",
"food under Rs. 400" and greetings don't need a language model: the right tool is obvious, and the
reply is a template filled from the tool's result through the same answer contract as Gemini's
replies (values come from the database, cards are rebuilt from it).

Two modes:

* normal (before Gemini): a rule fires only when the message is one clear request. Every word must
  belong to the rule or to a small list of filler words, so "track my order and cancel it" or "food
  under Rs. 400 that is spicy" go to Gemini instead.
* fallback (Gemini failed, out of quota or cooling down): the best matching rule fires even if the
  message has other words, and when none matches Joe says what it can still do.

English and Tamil. Sinhala goes to Gemini (beta, as in Joe 1).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import context

TAMIL = re.compile(r"[஀-௿]")
SINHALA = re.compile(r"[඀-෿]")
ORDER_ID = re.compile(r"\bJE-?\d{3,7}\b", re.I)

FILLER = set("""joe please pls plz can could would you i me my mine show tell what whats is are am the a an of for to
now right check see give list get know want wanna like how do does there any in on at all current latest need help
with about this it its quick just again thanks thank u ur hey hi hello let lets us so some yet still be have has
much many one ones did any""".split())

RANGE_WORDS = {"today": "today", "todays": "today", "week": "week", "weekly": "week", "weeks": "week",
               "month": "month", "monthly": "month", "this": None, "last": None, "past": None, "7": None, "30": None,
               "days": None}


@dataclass
class Plan:
    intent: str
    language: str
    tools: list[tuple[str, dict]] = field(default_factory=list)
    data: dict = field(default_factory=dict)


@dataclass
class Rule:
    intent: str
    roles: tuple[str, ...]
    en: list[str]
    words: set[str]
    ta: list[str] = field(default_factory=list)


RULES: list[Rule] = [
    # ---------------- customer
    Rule("order_status", ("customer",),
         [r"\btrack(ing)?\b.*\borders?\b", r"\bwhere('?s| is)?\b.*\borders?\b", r"\borders?\b.*\b(status|ready)\b",
          r"\bje-?\d{3,7}\b", r"\bstatus of\b.*\border\b"],
         {"order", "orders", "track", "tracking", "where", "wheres", "status", "ready", "is", "food", "je", "arrive",
          "arriving", "coming", "when", "will"},
         [r"ஆர்டர்.*(எங்கே|நிலை|தயார்)", r"(எங்கே|நிலை).*ஆர்டர்"]),
    Rule("order_history", ("customer",),
         [r"\b(order history|my orders|past orders|previous orders|recent orders|orders i placed)\b"],
         {"order", "orders", "history", "past", "previous", "recent", "placed", "last"},
         [r"என் ஆர்டர்கள்", r"ஆர்டர் வரலாறு"]),
    Rule("wallet", ("customer", "courier"), [r"\b(wallet|balance)\b"],
         {"wallet", "balance", "money", "left", "in", "account", "j", "eats"}, [r"பணப்பை", r"இருப்பு"]),
    Rule("cart", ("customer",), [r"\bcart\b", r"\bbasket\b"],
         {"cart", "basket", "total", "in", "items", "check", "inside"}, [r"கூடை"]),
    Rule("budget", ("customer",),
         [r"\b(under|below|less than|within|max|upto|up to|cheaper than|budget( of)?)\s*(rs\.?|lkr|rupees)?\s*(\d{2,5})\b",
          r"\b(\d{2,5})\s*(rs|lkr|rupees)?\s*(or less|budget|max)\b"],
         {"food", "something", "suggest", "recommend", "recommendations", "options", "items", "eat", "meal", "meals",
          "lunch", "dinner", "breakfast", "buy", "order", "anything", "budget", "cheap", "available", "under",
          "below", "less", "than", "within", "max", "upto", "up", "rs", "lkr", "rupees", "snack", "snacks", "or",
          "only", "find", "good"},
         [r"(\d{2,5})\s*(ரூபாய்க்குள்|ரூபாய்க்கு குறைவாக|ரூ\.?க்குள்)"]),
    Rule("available_food", ("customer",),
         [r"\bwhat('?s| is)? (food )?available\b", r"\bwhat can i (eat|order|get)\b", r"\bwhat food\b",
          r"\bi'?m hungry\b", r"\bsuggest (some )?food\b", r"\brecommend (some )?food\b"],
         {"food", "available", "eat", "order", "today", "hungry", "im", "suggest", "recommend", "something",
          "menu", "there"},
         [r"(இப்போது|இன்று).*(என்ன).*(கிடைக்கும்|உணவு)", r"பசிக்கிறது"]),
    Rule("open_now", ("customer", "courier", "cafeteria", "admin"),
         [r"\b(cafeterias?|canteens?)\b.*\bopen\b", r"\bopen\b.*\b(cafeterias?|canteens?)\b", r"\bwhat'?s open\b"],
         {"cafeteria", "cafeterias", "canteen", "canteens", "open", "which", "whats", "currently", "are"},
         [r"(கேண்டீன்|உணவகம்).*திறந்"]),
    # ---------------- rider
    Rule("available_jobs", ("courier",),
         [r"\b(available|open|any|new)\b.*\b(jobs?|deliver(y|ies))\b", r"\bjobs? (can i take|available)\b"],
         {"available", "open", "any", "new", "job", "jobs", "delivery", "deliveries", "take", "can"},
         [r"(கிடைக்கும்|புதிய).*(வேலை|டெலிவரி)", r"(வேலை|டெலிவரி).*கிடைக்கும்"]),
    Rule("my_deliveries", ("courier",),
         [r"\b(my|current|active|live)\b.*\b(jobs?|deliver(y|ies))\b", r"\bwhat'?s my (current )?job\b"],
         {"current", "active", "live", "job", "jobs", "delivery", "deliveries", "whats"},
         [r"என் (டெலிவரி|வேலை)"]),
    Rule("earnings", ("courier",), [r"\b(earn|earned|earnings|income|made)\b"],
         {"earn", "earned", "earnings", "income", "made", "today", "week", "this", "much", "money", "so", "far"},
         [r"வருமானம்", r"சம்பாதி"]),
    # ---------------- cafeteria
    Rule("kitchen_summary", ("cafeteria",),
         [r"\b(summary|summarise|summarize)\b", r"\bhow busy\b", r"\btoday'?s orders\b", r"\blow (on )?stock\b"],
         {"summary", "summarise", "summarize", "busy", "kitchen", "today", "todays", "orders", "low", "stock",
          "items", "which", "is", "of", "on"},
         [r"இன்றைய ஆர்டர்", r"சுருக்கம்"]),
    Rule("sales", ("cafeteria",),
         [r"\b(sales|revenue|best selling|bestsellers?|top items|sold most|popular)\b"],
         {"sales", "revenue", "best", "selling", "bestseller", "bestsellers", "top", "items", "sold", "most",
          "popular", "food", "today", "week", "month", "this", "last"},
         [r"விற்பனை"]),
    Rule("incoming", ("cafeteria",), [r"\b(incoming|new|pending|waiting)\b.*\borders?\b"],
         {"incoming", "new", "pending", "waiting", "orders", "order"}, [r"வரும் ஆர்டர்"]),
    # ---------------- admin
    Rule("platform_stats", ("admin",),
         [r"\bhow many orders\b", r"\borders (were )?placed\b", r"\b(total )?sales\b", r"\brevenue\b",
          r"\bplatform activity\b", r"\b(stats|statistics)\b", r"\b(most )?popular\b", r"\bbest selling\b",
          r"\btop items\b"],
         {"how", "many", "orders", "were", "placed", "total", "sales", "revenue", "platform", "activity", "stats",
          "statistics", "most", "popular", "food", "item", "items", "best", "selling", "top", "today", "week",
          "month", "this", "last", "analyse", "analyze", "todays"},
         [r"எத்தனை ஆர்டர்", r"விற்பனை"]),
    Rule("operations_now", ("admin",),
         [r"\b(pending|waiting)\b.*\borders?\b", r"\borders?\b.*\b(pending|waiting)\b"],
         {"pending", "waiting", "orders", "order", "now", "right"}, []),
    Rule("delivery_stats", ("admin",),
         [r"\bdeliver(y|ies)\b.*\b(completed|stats|statistics|done|times?)\b", r"\bhow many deliver(y|ies)\b"],
         {"delivery", "deliveries", "completed", "stats", "statistics", "done", "time", "times", "how", "many",
          "were", "week", "today", "month", "this", "last"}, []),
    Rule("issues", ("admin",),
         [r"\b(issues|problems|needs? attention|operational)\b", r"\bcommon complaints\b", r"\bcomplaints\b"],
         {"issues", "problems", "needs", "need", "attention", "operational", "common", "complaints", "most",
          "open", "what", "are", "there"}, [r"பிரச்சினை"]),
    Rule("users", ("admin",), [r"\b(user activity|new users|registrations|sign ?ups|how many users)\b"],
         {"user", "users", "activity", "new", "registrations", "signups", "sign", "ups", "how", "many", "week",
          "month", "today", "this", "last"}, []),
]

GREETINGS = {"hi", "hello", "hey", "hi joe", "hello joe", "hey joe", "good morning", "good afternoon",
             "good evening", "yo", "hola", "வணக்கம்", "வணக்கம் ஜோ"}
CAPABILITY_ASKS = {"help", "what can you do", "what can u do", "what do you do", "who are you", "how can you help",
                   "what can you help with", "what can you help me with"}


def language_of(text: str) -> str:
    if TAMIL.search(text):
        return "ta"
    if SINHALA.search(text):
        return "si"
    return "en"


def _words(text: str) -> list[str]:
    return re.findall(r"je-\d+|[a-z0-9]+", text.lower().replace("’", "").replace("'", ""))


def _range(words: list[str], default: str) -> str:
    for w in words:
        if RANGE_WORDS.get(w):
            return RANGE_WORDS[w]
    return default


def _budget(text: str) -> int | None:
    m = re.search(r"(\d{2,5})", text.replace(",", ""))
    return int(m.group(1)) if m else None


def route(user: dict, text: str, *, fallback: bool = False) -> Plan | None:
    lang = language_of(text)
    if lang == "si" and not fallback:
        return None
    norm = " ".join(text.lower().split()).strip(" ?!.,")
    if norm in GREETINGS or norm.rstrip("!") in GREETINGS:
        return Plan("greeting", lang)
    if norm in CAPABILITY_ASKS:
        return Plan("capabilities", lang)
    words = _words(text)
    role = user["role"]
    if len(words) > 18 and not fallback:
        return None
    for rule in RULES:
        if role not in rule.roles:
            continue
        if lang == "ta":
            if not any(re.search(p, text) for p in rule.ta):
                continue
            if not fallback and len(text.split()) > 8:
                continue
        else:
            if not any(re.search(p, text, re.I) for p in rule.en):
                continue
            if not fallback:
                leftover = [w for w in words if w not in FILLER and w not in rule.words and w not in RANGE_WORDS
                            and not w.isdigit() and not ORDER_ID.fullmatch(w) and w not in ("rs.", "'s", "s")]
                if leftover:
                    continue
        return _plan(rule.intent, user, text, words, lang)
    return None


def _plan(intent: str, user: dict, text: str, words: list[str], lang: str) -> Plan:
    p = Plan(intent, lang)
    if intent == "order_status":
        m = ORDER_ID.search(text)
        if m:
            oid = m.group().upper()
            oid = oid if "-" in oid else oid[:2] + "-" + oid[2:]
            p.tools = [("get_my_order", {"order_id": oid})]
        else:
            p.tools = [("get_my_orders", {"status": "active", "limit": 3})]
    elif intent == "order_history":
        p.tools = [("get_my_orders", {"limit": 5})]
    elif intent == "wallet":
        p.tools = [("get_my_earnings", {})] if user["role"] == "courier" else [("get_my_wallet", {"limit": 3})]
    elif intent == "cart":
        p.tools = [("get_cart", {})]
    elif intent == "budget":
        budget = _budget(text)
        p.data["budget"] = budget
        p.tools = [("recommend_food", {"budget_max": budget, "limit": 3})]
    elif intent == "available_food":
        p.tools = [("recommend_food", {"limit": 4})]
    elif intent == "open_now":
        p.tools = [("list_cafeterias", {})]
    elif intent == "available_jobs":
        p.tools = [("get_available_jobs", {})]
    elif intent == "my_deliveries":
        p.tools = [("get_my_deliveries", {})]
    elif intent == "earnings":
        p.tools = [("get_my_earnings", {})]
    elif intent == "kitchen_summary":
        p.tools = [("get_my_kitchen_summary", {})]
    elif intent == "sales":
        p.tools = [("get_sales_summary", {"range": _range(words, "today")})]
    elif intent == "incoming":
        p.tools = [("get_incoming_orders", {})]
    elif intent == "platform_stats":
        p.tools = [("get_platform_stats", {"range": _range(words, "today")})]
    elif intent == "operations_now":
        p.tools = [("get_operations_now", {})]
    elif intent == "delivery_stats":
        p.tools = [("get_delivery_stats", {"range": _range(words, "today")})]
    elif intent == "issues":
        p.tools = [("get_operational_issues", {})]
    elif intent == "users":
        p.tools = [("get_user_activity", {"range": _range(words, "week")})]
    return p


# ---------------------------------------------------------------- replies
T = {
    "en": {
        "greeting": "Hi! I'm Joe, your J-Eats assistant.",
        "no_active": "You have no active orders right now.",
        "order_line": "- {{name:%s}} is {{status:%s}}",
        "orders_intro": "Here are your orders:",
        "no_orders": "You haven't placed any orders yet.",
        "not_found": "That order isn't among your orders.",
        "balance": "Your wallet balance is {{balance}}.",
        "rider_balance": "Your wallet balance is {{earnings:balance}}, with {{earnings:pendingPayout}} waiting as a payout.",
        "cart_empty": "Your cart is empty. Want me to suggest something?",
        "cart": "Your cart's food subtotal is {{stat:cart_subtotal}}. The delivery fee and any promo are worked out at checkout.",
        "budget": "Here are options under Rs. %s you can order now:",
        "budget_none": "Nothing that can be ordered right now fits under Rs. %s.",
        "food": "Here's what you can order right now:",
        "food_none": "Nothing can be ordered right now. Cafeterias may be closed or ordering may be paused.",
        "item_line": "- {{name:%s}} at {{price:%s}}",
        "open": "Open now:",
        "open_line": "- {{name:%s}} (wait about {{wait:%s}})",
        "none_open": "No cafeteria is open right now.",
        "jobs": "There %s %d job%s you can take now.",
        "jobs_offline": "You're Offline, so open jobs aren't shown. Switch Online on your Dashboard to see them.",
        "no_jobs": "There are no open jobs right now.",
        "deliveries": "You have %d live deliver%s.",
        "no_deliveries": "You have no live deliveries right now.",
        "earnings": "Today you've earned {{earnings:today}}, and {{earnings:week}} over the last 7 days. Your balance is {{earnings:balance}}.",
        "kitchen": "%s: %d orders today. Queue: %d, about %d min wait.",
        "low_stock": " Low on stock: %s.",
        "sales": "%s: %d orders, food sales {{stat:sales}}, average order {{stat:average_order}}.",
        "top": " Most popular: %s.",
        "incoming": "%d order%s in your kitchen right now.",
        "no_incoming": "No orders are waiting in your kitchen right now.",
        "platform": "%s: %d orders (%d delivered, %d cancelled, %d active). Revenue {{stat:revenue}}.",
        "ops": "Right now: %d waiting to be accepted, %d cooking, %d ready (%d without a rider), %d on the way.",
        "delivery": "Here are the delivery numbers.",
        "issues": "Here's what needs attention.",
        "users": "Here's the user activity.",
        "basic": "I'm running in basic mode for a moment, so I can only do quick things right now. Try one of these:",
        "busy_suffix": "(Joe answered this without the AI, to save its free quota.)",
    },
    "ta": {
        "greeting": "வணக்கம்! நான் ஜோ, உங்கள் J-Eats உதவியாளர்.",
        "no_active": "இப்போது உங்களுக்கு செயலில் உள்ள ஆர்டர்கள் எதுவும் இல்லை.",
        "order_line": "- {{name:%s}}: {{status:%s}}",
        "orders_intro": "உங்கள் ஆர்டர்கள்:",
        "no_orders": "நீங்கள் இன்னும் எந்த ஆர்டரும் செய்யவில்லை.",
        "not_found": "அந்த ஆர்டர் உங்கள் ஆர்டர்களில் இல்லை.",
        "balance": "உங்கள் பணப்பை இருப்பு {{balance}}.",
        "rider_balance": "உங்கள் பணப்பை இருப்பு {{earnings:balance}}.",
        "cart_empty": "உங்கள் கூடை காலியாக உள்ளது.",
        "cart": "உங்கள் கூடையின் உணவு மொத்தம் {{stat:cart_subtotal}}. டெலிவரி கட்டணம் செக்அவுட்டில் கணக்கிடப்படும்.",
        "budget": "இப்போது ஆர்டர் செய்யக்கூடிய ரூ. %s க்குள் உள்ள உணவுகள்:",
        "budget_none": "இப்போது ரூ. %s க்குள் ஆர்டர் செய்யக்கூடிய உணவு இல்லை.",
        "food": "இப்போது ஆர்டர் செய்யக்கூடியவை:",
        "food_none": "இப்போது எதையும் ஆர்டர் செய்ய முடியாது.",
        "item_line": "- {{name:%s}}: {{price:%s}}",
        "open": "இப்போது திறந்துள்ளவை:",
        "open_line": "- {{name:%s}} (காத்திருப்பு {{wait:%s}})",
        "none_open": "இப்போது எந்த உணவகமும் திறக்கவில்லை.",
        "jobs": "இப்போது %d வேலைகள் உள்ளன.",
        "jobs_offline": "நீங்கள் Offline இல் உள்ளீர்கள். வேலைகளைப் பார்க்க Online செய்யுங்கள்.",
        "no_jobs": "இப்போது திறந்த வேலைகள் இல்லை.",
        "deliveries": "உங்களிடம் %d டெலிவரிகள் உள்ளன.",
        "no_deliveries": "இப்போது உங்களிடம் டெலிவரி இல்லை.",
        "earnings": "இன்று {{earnings:today}}, கடந்த 7 நாட்களில் {{earnings:week}} சம்பாதித்துள்ளீர்கள்.",
        "kitchen": "%s: இன்று %d ஆர்டர்கள். வரிசை %d, சுமார் %d நிமிடம்.",
        "low_stock": " குறைந்த இருப்பு: %s.",
        "sales": "%s: %d ஆர்டர்கள், உணவு விற்பனை {{stat:sales}}.",
        "top": " அதிகம் விற்றவை: %s.",
        "incoming": "உங்கள் சமையலறையில் %d ஆர்டர்கள் உள்ளன.",
        "no_incoming": "இப்போது காத்திருக்கும் ஆர்டர்கள் இல்லை.",
        "platform": "%s: %d ஆர்டர்கள் (%d டெலிவரி, %d ரத்து, %d செயலில்). வருவாய் {{stat:revenue}}.",
        "ops": "இப்போது: %d ஏற்கக் காத்திருக்கின்றன, %d சமைக்கப்படுகின்றன, %d தயார், %d வழியில்.",
        "delivery": "டெலிவரி புள்ளிவிவரங்கள்.",
        "issues": "கவனிக்க வேண்டியவை.",
        "users": "பயனர் செயல்பாடு.",
        "basic": "இப்போது அடிப்படை முறையில் இயங்குகிறேன். இவற்றை முயற்சிக்கவும்:",
        "busy_suffix": "",
    },
}

CAPABILITIES = {
    "customer": "I can find and recommend food that's available now, check your cart, prepare an order for you to "
                "confirm, track your orders, check your wallet and payments, explain the rules, and help you report "
                "a problem with an order.",
    "courier": "I can show jobs you can take, your live deliveries and earnings, prepare accepting or picking up a "
               "job for you to confirm, and explain how deliveries, fees and payouts work.",
    "cafeteria": "I can summarise today's orders, list incoming orders, show sales and popular items, check stock, "
                 "and prepare the next kitchen step on an order for you to confirm.",
    "admin": "I can report orders, sales, popular food, deliveries and user activity for today, the week or the "
             "month, show what's happening right now, and list issues that need attention.",
}
CAPABILITIES_TA = {
    "customer": "உணவைப் பரிந்துரைக்க, ஆர்டர் தயாரிக்க, ஆர்டர்களைக் கண்காணிக்க, பணப்பையைச் சரிபார்க்க உதவுவேன்.",
    "courier": "கிடைக்கும் வேலைகள், உங்கள் டெலிவரிகள், வருமானம் ஆகியவற்றைக் காட்டுவேன்.",
    "cafeteria": "இன்றைய ஆர்டர்கள், விற்பனை, இருப்பு ஆகியவற்றைச் சுருக்கமாகக் கூறுவேன்.",
    "admin": "ஆர்டர்கள், விற்பனை, டெலிவரி, பயனர் புள்ளிவிவரங்களைக் காட்டுவேன்.",
}


def render(plan: Plan, user: dict, results: list[dict], page: str | None) -> dict:
    """The answer args (reply with placeholders, refs, follow_ups, language) for a plan's tool results."""
    t = T.get(plan.language, T["en"])
    lang = plan.language if plan.language in ("en", "ta") else "en"
    hint = context.hint(user, page, lang)
    r = results[0] if results else {}
    refs: list[dict] = []
    lines: list[str] = []
    i = plan.intent
    if i == "greeting":
        lines = [t["greeting"] + " " + hint["greeting"]]
    elif i == "capabilities":
        lines = [(CAPABILITIES_TA if lang == "ta" else CAPABILITIES).get(user["role"], CAPABILITIES["customer"])]
    elif i == "order_status":
        if "error" in r:
            lines = [t["not_found"]]
        else:
            orders = r.get("orders") if "orders" in r else ([r] if r.get("id") else [])
            if not orders:
                lines = [t["no_active"]]
            else:
                lines = [t["order_line"] % (o["id"], o["id"]) for o in orders]
                refs = [{"kind": "order", "id": o["id"]} for o in orders]
    elif i == "order_history":
        orders = r.get("orders") or []
        lines = [t["orders_intro"]] + [t["order_line"] % (o["id"], o["id"]) for o in orders] if orders else [t["no_orders"]]
        refs = [{"kind": "order", "id": o["id"]} for o in orders]
    elif i == "wallet":
        if user["role"] == "courier":
            lines, refs = [t["rider_balance"]], [{"kind": "wallet", "id": "wallet"}]
        else:
            lines, refs = [t["balance"]], [{"kind": "wallet", "id": "wallet"}]
    elif i == "cart":
        lines = [t["cart"]] if r.get("cart") else [t["cart_empty"]]
        refs = [{"kind": "item", "id": c["itemId"]} for c in r.get("cart", []) if c.get("name")]
    elif i in ("budget", "available_food"):
        items = r.get("items") or []
        if items:
            head = t["budget"] % plan.data.get("budget") if i == "budget" else t["food"]
            lines = [head] + [t["item_line"] % (x["id"], x["id"]) for x in items]
            refs = [{"kind": "item", "id": x["id"]} for x in items]
        else:
            lines = [t["budget_none"] % plan.data.get("budget") if i == "budget" else t["food_none"]]
    elif i == "open_now":
        open_ = [c for c in r.get("cafeterias", []) if c.get("openNow")]
        lines = [t["open"]] + [t["open_line"] % (c["id"], c["id"]) for c in open_] if open_ else [t["none_open"]]
        refs = [{"kind": "vendor", "id": c["id"]} for c in open_[:5]]
    elif i == "available_jobs":
        n = r.get("count", 0)
        if "error" in r:
            lines = [r["error"]]
        elif not r.get("online", True):
            lines = [t["jobs_offline"]]
        elif n:
            lines = [t["jobs"] % (("is", n, "") if n == 1 else ("are", n, "s"))] if lang == "en" else [t["jobs"] % n]
        else:
            lines = [t["no_jobs"]]
    elif i == "my_deliveries":
        n = r.get("count", 0)
        lines = [(t["deliveries"] % ((n, "y") if n == 1 else (n, "ies")) if lang == "en" else t["deliveries"] % n)
                 if n else t["no_deliveries"]]
    elif i == "earnings":
        lines, refs = [t["earnings"]], [{"kind": "wallet", "id": "wallet"}]
    elif i == "kitchen_summary":
        if "error" in r:
            lines = [r["error"]]
        else:
            total = sum(r.get("ordersTodayByStatus", {}).values())
            line = t["kitchen"] % (r.get("cafeteria"), total, r.get("queueLength", 0), r.get("waitMinutes", 0))
            low = [x["name"] for x in r.get("lowStock", [])][:5]
            lines = [line + (t["low_stock"] % ", ".join(low) if low else "")]
    elif i == "sales":
        if "error" in r:
            lines = [r["error"]]
        else:
            label = {"today": "Today", "week": "Last 7 days", "month": "Last 30 days"}[r["range"]]
            top = ", ".join(x["name"] for x in r.get("topItems", [])[:3])
            lines = [t["sales"] % (label, r["orders"]) + (t["top"] % top if top else "")]
    elif i == "incoming":
        n = r.get("count", 0)
        lines = [(t["incoming"] % ((n, "") if n == 1 else (n, "s")) if lang == "en" else t["incoming"] % n)
                 if n else t["no_incoming"]]
    elif i == "platform_stats":
        label = {"today": "Today", "week": "Last 7 days", "month": "Last 30 days"}[r["range"]]
        top = ", ".join(x["name"] for x in r.get("topItems", [])[:3])
        lines = [t["platform"] % (label, r["orders"], r["delivered"], r["cancelled"], r["active"])
                 + (t["top"] % top if top else "")]
    elif i == "operations_now":
        lines = [t["ops"] % (r["placed"], r["preparing"], r["ready"], r["readyWithoutRider"], r["onTheWay"])
                 if lang == "en" else t["ops"] % (r["placed"], r["preparing"], r["ready"], r["onTheWay"])]
    elif i == "delivery_stats":
        lines = [t["delivery"]]
    elif i == "issues":
        lines = [t["issues"]]
    elif i == "users":
        lines = [t["users"]]
    return {"reply": "\n".join(lines), "refs": refs, "follow_ups": hint["suggestions"][:3], "language": lang}


def basic_mode_reply(user: dict, page: str | None, language: str) -> dict:
    lang = language if language in ("en", "ta") else "en"
    hint = context.hint(user, page, lang)
    return {"reply": T[lang]["basic"], "refs": [], "follow_ups": hint["suggestions"][:3], "language": lang}
