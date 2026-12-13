"""Joe 2.0: the deterministic router, role tools, the free-tier meter and fallbacks.

Gemini is always the scripted fake (conftest.fake_gemini); the router, the cache and the meter are
switched on per test (conftest turns them off for the Joe 1 tests).
"""
import pytest
from conftest import answer, ask, call, joe_ready, login

from assistant import cache
from assistant.gemini_client import GeminiError


@pytest.fixture()
def joe2(app):
    app.config["AI_ROUTER_ENABLED"] = True
    app.config["AI_CACHE_SECONDS"] = 600
    cache.clear()
    yield app
    cache.clear()


def _headers(client, role, ident, **kw):
    res = login(client, role, ident, **kw)
    assert res.status_code == 200, res.get_json()
    return {"Authorization": f"Bearer {res.get_json()['token']}"}


@pytest.fixture()
def rider_headers(client):
    return _headers(client, "courier", "ari@sjp.ac.lk")


@pytest.fixture()
def kitchen_headers(client):
    return _headers(client, "cafeteria", "canteen@sjp.ac.lk")


def _kinds(res, kind):
    return [c for c in res.get_json()["cards"] if c["kind"] == kind]


# ---------------------------------------------------------------- router: no Gemini calls
def test_greeting_needs_no_gemini(joe2, client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    res = ask(client, customer_headers, conv, "Hi Joe", page="/customer/pre-orders")
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["mode"] == "router" and "Joe" in body["reply"]
    assert body["suggestions"]  # page-aware chips
    assert fake_gemini.sessions == []


def test_wallet_balance_from_database_without_gemini(joe2, client, customer_headers, fake_gemini, sql):
    sql("UPDATE wallets SET balance = 1234.50 WHERE user_id = 'u_cus'")
    conv = joe_ready(client, customer_headers)
    res = ask(client, customer_headers, conv, "What's my wallet balance?")
    body = res.get_json()
    assert body["mode"] == "router", body
    assert "Rs. 1,234.50" in body["reply"] or "1,234.5" in body["reply"]
    assert _kinds(res, "wallet")
    assert fake_gemini.sessions == []


def test_budget_recommendation_only_orderable_items_under_budget(joe2, client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    res = ask(client, customer_headers, conv, "Suggest food under Rs. 500")
    body = res.get_json()
    assert body["mode"] == "router", body
    items = _kinds(res, "item")
    assert items and all(i["price"] <= 500 and i["available"] for i in items)
    assert fake_gemini.sessions == []


def test_tamil_budget_and_order_status(joe2, client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    res = ask(client, customer_headers, conv, "500 ரூபாய்க்குள் உணவு")
    assert res.get_json()["mode"] == "router" and res.get_json()["language"] == "ta"
    res = ask(client, customer_headers, conv, "என் ஆர்டர் எங்கே?")
    assert res.get_json()["mode"] == "router" and res.get_json()["language"] == "ta"
    assert fake_gemini.sessions == []


def test_compound_request_goes_to_gemini(joe2, client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(answer("Sure."))
    res = ask(client, customer_headers, conv, "Track my order and tell me if I can still cancel it")
    assert res.get_json()["mode"] == "gemini"
    assert len(fake_gemini.sessions) == 1


def test_order_status_only_own_orders(joe2, client, customer_headers, fake_gemini, sql):
    other = sql("SELECT id FROM orders WHERE customer_id <> 'u_cus' LIMIT 1")
    conv = joe_ready(client, customer_headers)
    if other:
        res = ask(client, customer_headers, conv, f"Where is order {other[0]['id']}?")
        body = res.get_json()
        assert body["mode"] == "router"
        assert "isn't among your orders" in body["reply"]
        assert not _kinds(res, "order")


# ---------------------------------------------------------------- roles
def test_rider_available_jobs_card(joe2, client, rider_headers, fake_gemini):
    conv = joe_ready(client, rider_headers)
    res = ask(client, rider_headers, conv, "Show available jobs")
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["mode"] == "router"
    assert _kinds(res, "jobs")


def test_cafeteria_sales_summary_uses_stat_placeholders(joe2, client, kitchen_headers, fake_gemini):
    conv = joe_ready(client, kitchen_headers)
    res = ask(client, kitchen_headers, conv, "Sales this week")
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["mode"] == "router"
    assert "{{" not in body["reply"] and "Rs." in body["reply"]
    stats = _kinds(res, "stats")
    assert stats and stats[0]["range"] == "Last 7 days"


def test_admin_platform_stats_and_issues(joe2, client, admin_headers, fake_gemini):
    conv = joe_ready(client, admin_headers)
    res = ask(client, admin_headers, conv, "How many orders were placed today?")
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["mode"] == "router" and "orders" in body["reply"]
    assert _kinds(res, "stats")
    res = ask(client, admin_headers, conv, "What needs attention?")
    assert _kinds(res, "stats")[0]["title"] == "Things that need attention"


def test_customer_cannot_use_admin_tools(client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("get_platform_stats", range="today"), answer("I can't see that."))
    res = ask(client, customer_headers, conv, "Platform revenue please")
    assert res.status_code == 200
    result = fake_gemini.last.tool_results[0][0]["result"]
    assert "error" in result and "not available" in result["error"]
    names = {t["name"] for t in fake_gemini.last.tools}
    assert "get_platform_stats" not in names and "get_available_jobs" not in names


def test_rider_cannot_read_kitchen_or_prepare_orders(client, rider_headers, fake_gemini):
    conv = joe_ready(client, rider_headers)
    fake_gemini.script([call("get_incoming_orders"), call("prepare_order", items=[{"item_id": "m_rolls", "quantity": 1}])],
                       answer("No."))
    ask(client, rider_headers, conv, "show kitchen orders")
    results = fake_gemini.last.tool_results[0]
    assert all("error" in r["result"] for r in results)


def test_admin_stats_money_placeholders_filled_and_raw_money_removed(client, admin_headers, fake_gemini):
    conv = joe_ready(client, admin_headers)
    fake_gemini.script(call("get_platform_stats", range="month"),
                       answer("Revenue this month was {{stat:revenue}}. It was about Rs. 999,999 last year.",
                              refs=[{"kind": "stats", "id": "Platform activity"}]))
    res = ask(client, admin_headers, conv, "Revenue this month vs last year?")
    body = res.get_json()
    assert "Revenue this month was Rs." in body["reply"]
    assert "999,999" not in body["reply"]
    assert _kinds(res, "stats")


# ---------------------------------------------------------------- free tier
def test_quota_exhausted_falls_back_to_router(joe2, client, customer_headers, fake_gemini):
    joe2.config["AI_GEMINI_RPM"] = 0
    conv = joe_ready(client, customer_headers)
    res = ask(client, customer_headers, conv, "Could you please track my order for me, I'm worried about lunch")
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["mode"] == "fallback"
    assert fake_gemini.sessions and not fake_gemini.last.user_texts  # the session never reached Gemini


def test_gemini_rate_limit_starts_cooldown_and_basic_mode(joe2, client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(GeminiError("rate_limited", 429))
    res = ask(client, customer_headers, conv, "Explain how the pre-order reminder timing interacts with exams")
    body = res.get_json()
    assert res.status_code == 200, body
    assert body["mode"] == "basic" and body["suggestions"]
    # The cooldown is on: the next message doesn't try Gemini at all.
    res = ask(client, customer_headers, conv, "Explain the refund policy in detail for wallet orders please")
    assert res.get_json()["mode"] in ("basic", "fallback")
    assert len(fake_gemini.sessions) == 2 and not fake_gemini.sessions[1].user_texts


def test_help_answers_are_cached_per_role(joe2, client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    fake_gemini.script(call("search_help", query="refunds"), answer("Refunds go to your wallet."))
    first = ask(client, customer_headers, conv, "How do refunds work?").get_json()
    conv2 = client.post("/api/ai/conversations", headers=customer_headers).get_json()["id"]
    second = ask(client, customer_headers, conv2, "How do refunds work?").get_json()
    assert first["reply"] == second["reply"] == "Refunds go to your wallet."
    assert second["mode"] == "cache" and len(fake_gemini.sessions) == 1


def test_page_hint_is_role_and_page_aware(client, customer_headers, admin_headers):
    res = client.get("/api/ai/hint?page=/customer/pre-orders&cart=" +
                     '[{"itemId":"m_rolls","quantity":2}]', headers=customer_headers)
    body = res.get_json()
    assert body["page"] == "cart" and "2 items" in body["greeting"]
    # An admin can't get a customer page's hint by sending its path.
    res = client.get("/api/ai/hint?page=/customer/pre-orders", headers=admin_headers)
    assert res.get_json()["page"] == "admin_dashboard"


def test_cart_context_is_priced_from_database(joe2, client, customer_headers, fake_gemini):
    conv = joe_ready(client, customer_headers)
    res = ask(client, customer_headers, conv, "What's in my cart?",
              context={"cart": [{"itemId": "m_rolls", "quantity": 2, "unitPrice": 1}]})
    body = res.get_json()
    assert body["mode"] == "router"
    assert "Rs. 760" in body["reply"]  # 2 × 380 from the database, never the browser's price
